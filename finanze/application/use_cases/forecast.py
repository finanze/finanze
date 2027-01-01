from __future__ import annotations

import logging
from copy import deepcopy
from datetime import date
from typing import Callable, Dict, Optional
from uuid import UUID

from application.ports.auto_contributions_port import AutoContributionsPort
from application.ports.entity_port import EntityPort
from application.ports.exchange_rate_storage import ExchangeRateStorage
from application.ports.loan_calculator_port import LoanCalculatorPort
from application.ports.pending_flow_port import PendingFlowPort
from application.ports.periodic_flow_port import PeriodicFlowPort
from application.ports.position_port import PositionPort
from application.ports.real_estate_port import RealEstatePort
from application.ports.rental_calculator_port import RentalCalculatorPort
from dateutil.relativedelta import relativedelta
from domain.auto_contributions import (
    ContributionFrequency,
    ContributionQueryRequest,
    ContributionTargetType,
    PeriodicContribution,
)
from domain.dezimal import Dezimal, sum_of
from domain.earnings_expenses import FlowFrequency, FlowStatus, FlowType
from domain.exception.exceptions import CalculationInputError
from domain.forecast import (
    CashDelta,
    ForecastRequest,
    ForecastResult,
    RealEstateEquityForecast,
)
from domain.global_position import (
    INSTALLMENT_TO_FLOW_FREQ,
    Accounts,
    AccountType,
    AlternativeInvestments,
    AlternativeStructure,
    CryptoCurrencies,
    Deposits,
    EntitiesPosition,
    FactoringInvestments,
    FundInvestments,
    FundPortfolios,
    GlobalPosition,
    Loans,
    ProductType,
    RealEstateCFInvestments,
    StockInvestments,
)
from domain.loan_calculator import LoanPaymentsParams
from domain.payment_dates import payment_dates
from domain.real_estate import RealEstate
from domain.use_cases.forecast import Forecast

CONTRIBUTION_TO_FLOW_FREQ = {
    ContributionFrequency.WEEKLY: FlowFrequency.WEEKLY,
    ContributionFrequency.BIWEEKLY: FlowFrequency.BIWEEKLY,
    ContributionFrequency.MONTHLY: FlowFrequency.MONTHLY,
    ContributionFrequency.BIMONTHLY: FlowFrequency.EVERY_TWO_MONTHS,
    ContributionFrequency.EVERY_FOUR_MONTHS: FlowFrequency.EVERY_FOUR_MONTHS,
    ContributionFrequency.QUARTERLY: FlowFrequency.QUARTERLY,
    ContributionFrequency.SEMIANNUAL: FlowFrequency.SEMIANNUALLY,
    ContributionFrequency.YEARLY: FlowFrequency.YEARLY,
}


def _calculate_value_increase(from_date: date, to_date: date, annual_increase: Dezimal):
    if annual_increase is None or annual_increase <= Dezimal(0):
        return Dezimal(0)
    months_delta = relativedelta(to_date, from_date)
    months = (
        months_delta.years * 12
        + months_delta.months
        + (1 if months_delta.days > 0 else 0)
    )
    if months <= 0:
        return Dezimal(0)
    monthly_increase = Dezimal(1) + (annual_increase / 12)
    v = Dezimal(1)
    for _ in range(months):
        v = v * monthly_increase
    return v - Dezimal(1)


class ForecastImpl(Forecast):
    def __init__(
        self,
        position_port: PositionPort,
        auto_contributions_port: AutoContributionsPort,
        periodic_flow_port: PeriodicFlowPort,
        pending_flow_port: PendingFlowPort,
        real_estate_port: RealEstatePort,
        entity_port: EntityPort,
        rental_calculator: RentalCalculatorPort,
        loan_calculator: LoanCalculatorPort,
        exchange_rate_storage: ExchangeRateStorage,
    ) -> None:
        self._position_port = position_port
        self._auto_contributions_port = auto_contributions_port
        self._periodic_flow_port = periodic_flow_port
        self._pending_flow_port = pending_flow_port
        self._real_estate_port = real_estate_port
        self._entity_port = entity_port
        self._rental_calculator = rental_calculator
        self._loan_calculator = loan_calculator
        self._exchange_rate_storage = exchange_rate_storage

        self._log = logging.getLogger(__name__)

    # ---------- Real estate ----------
    async def _get_real_estate(self) -> list[RealEstate]:
        real_estate = await self._real_estate_port.get_all()
        hashes = {h for estate in real_estate for h in estate.linked_loan_hashes}
        if hashes:
            loans_by_hash = await self._position_port.get_loans_by_hash(list(hashes))
            for estate in real_estate:
                estate.update_linked_loans(loans_by_hash)
        return real_estate

    async def _project_real_estate(
        self,
        real_estate: list[RealEstate],
        target: date,
        include_taxes: bool,
        cash_delta: Dict[str, Dezimal],
    ) -> list[RealEstateEquityForecast]:
        """Adds what the properties collect and pay to the cash, and returns
        what is owned of each one."""
        params_by_estate = [(estate, estate.rental_params()) for estate in real_estate]
        rates = (
            await self._exchange_rate_storage.get()
            if any(params.has_foreign_currency for _, params in params_by_estate)
            else {}
        )
        months = self._months_until(target)
        results: list[RealEstateEquityForecast] = []
        for estate, params in params_by_estate:
            if not include_taxes:
                params.marginal_tax_rate = None
            try:
                analysis = self._rental_calculator.analyze(params, rates)
                periods = self._rental_calculator.project(params, rates, target)
            except CalculationInputError as e:
                self._log.warning(f"Real estate {estate.id} left out of forecast: {e}")
                continue

            net_cash = sum_of(period.net_cashflow for period in periods)
            if net_cash != 0:
                cash_delta[estate.currency] = (
                    cash_delta.get(estate.currency, Dezimal(0)) + net_cash
                )

            debt_at_target = periods[-1].debt
            value_at_target = self._apply_appreciation(
                params.market_value, months, estate.valuation_info.annual_appreciation
            )
            results.append(
                RealEstateEquityForecast(
                    id=estate.id,
                    equity_now=analysis.equity,
                    equity_at_target=value_at_target - debt_at_target,
                    principal_outstanding_now=analysis.debt,
                    principal_outstanding_at_target=debt_at_target,
                    currency=estate.currency,
                )
            )
        return results

    def _months_until(self, target: date) -> int:
        delta = relativedelta(target, date.today())
        return delta.years * 12 + delta.months + (1 if delta.days > 0 else 0)

    def _apply_appreciation(
        self, value: Dezimal, months: int, annual_appr: Optional[Dezimal]
    ) -> Dezimal:
        if annual_appr is None or months <= 0:
            return value
        monthly_appr = Dezimal(1) + (annual_appr / 12)
        v = value
        for _ in range(months):
            v = v * monthly_appr
        return v

    # ---------- Cash delta from pending and periodic flows ----------
    async def _build_cash_delta_from_flows(
        self, target: date, real_estate: list[RealEstate]
    ) -> Dict[str, Dezimal]:
        today = date.today()
        cash_delta: Dict[str, Dezimal] = {}
        # Pending flows
        pending_flows = await self._pending_flow_port.get_all()
        for pf in pending_flows:
            if pf.status != FlowStatus.ACTIVE:
                continue
            when = pf.date or today
            if when > target:
                continue
            sign = (
                Dezimal(1)
                if pf.flow_type.name == FlowType.EARNING.name
                else Dezimal(-1)
            )
            cash_delta[pf.currency] = (
                cash_delta.get(pf.currency, Dezimal(0)) + sign * pf.amount
            )
        # Periodic flows (exclude linked flows)
        linked_ids = {
            flow.periodic_flow_id for estate in real_estate for flow in estate.flows
        }
        periodic_flows = await self._periodic_flow_port.get_all()
        for flow in periodic_flows:
            if not flow.enabled:
                continue
            if flow.id in linked_ids:
                continue
            count = sum(
                1
                for _ in payment_dates(
                    flow.since, flow.frequency, flow.until, today, target
                )
            )
            if count <= 0:
                continue
            sign = (
                Dezimal(1)
                if flow.flow_type.name == FlowType.EARNING.name
                else Dezimal(-1)
            )
            total = sign * flow.amount * Dezimal(count)
            cash_delta[flow.currency] = (
                cash_delta.get(flow.currency, Dezimal(0)) + total
            )
        return cash_delta

    # ---------- Contributions ----------
    async def _apply_auto_contributions(
        self,
        target: date,
        forecast_positions: Dict[str, GlobalPosition],
        excluded_entities: Optional[list[UUID]],
        cash_delta: Dict[str, Dezimal],
    ) -> None:
        contrib_map = await self._auto_contributions_port.get_all_grouped_by_entity(
            ContributionQueryRequest(excluded_entities=excluded_entities)
        )
        for entity, contribs in contrib_map.items():
            entity_id = str(entity.id)
            gp = forecast_positions.get(entity_id)
            if not gp:
                continue
            for pc in contribs.periodic:
                if not pc.active:
                    continue
                occ = len(self._contribution_dates(pc, target))
                if occ <= 0:
                    continue
                total = pc.amount * Dezimal(occ)
                # Apply to target position
                self._apply_contribution_to_position(
                    gp, pc.target_type, pc.target, total
                )
                # Subtract cash from cash_delta in the contribution currency
                cash_delta[pc.currency] = (
                    cash_delta.get(pc.currency, Dezimal(0)) - total
                )

    def _apply_contribution_to_position(
        self,
        gp: GlobalPosition,
        target_type: ContributionTargetType,
        target: Optional[str],
        total: Dezimal,
    ) -> None:
        handlers: dict[
            ContributionTargetType,
            Callable[[GlobalPosition, Optional[str], Dezimal], None],
        ] = {
            ContributionTargetType.STOCK_ETF: self._apply_stock_contribution,
            ContributionTargetType.FUND: self._apply_fund_contribution,
            ContributionTargetType.FUND_PORTFOLIO: self._apply_fund_portfolio_contribution,
            ContributionTargetType.CRYPTO: self._apply_crypto_contribution,
        }
        fn = handlers.get(target_type)
        if fn:
            fn(gp, target, total)

    def _apply_stock_contribution(
        self, gp: GlobalPosition, target: Optional[str], total: Dezimal
    ) -> None:
        if ProductType.STOCK_ETF not in gp.products:
            return
        stock_inv: StockInvestments = gp.products[ProductType.STOCK_ETF]
        for s in stock_inv.entries:
            if getattr(s, "isin", None) == target:
                s.initial_investment = s.initial_investment + total
                s.market_value = s.market_value + total
                return

    def _apply_fund_contribution(
        self, gp: GlobalPosition, target: Optional[str], total: Dezimal
    ) -> None:
        if ProductType.FUND not in gp.products:
            return
        fund_inv: FundInvestments = gp.products[ProductType.FUND]
        for f in fund_inv.entries:
            if getattr(f, "isin", None) == target:
                f.initial_investment = f.initial_investment + total
                f.market_value = f.market_value + total
                return

    def _apply_fund_portfolio_contribution(
        self, gp: GlobalPosition, target: Optional[str], total: Dezimal
    ) -> None:
        # Try to allocate proportionally to funds linked to the portfolio identified by target IBAN
        if target is None:
            return
        if ProductType.ACCOUNT not in gp.products:
            return
        accounts: Accounts = gp.products[ProductType.ACCOUNT]
        acc_match = None
        for acc in accounts.entries:
            if acc.type.name == "FUND_PORTFOLIO" and acc.iban == target:
                acc_match = acc
                break
        if acc_match is None:
            return
        # Find portfolio linked to this account
        portfolio = None
        if ProductType.FUND_PORTFOLIO in gp.products:
            portfolios: FundPortfolios = gp.products[ProductType.FUND_PORTFOLIO]
            for p in portfolios.entries:
                # Match either by account_id or by nested account IBAN when available
                if (p.account_id and p.account_id == acc_match.id) or (
                    getattr(p, "account", None) is not None
                    and getattr(p.account, "iban", None) == target
                ):
                    portfolio = p
                    break
        # Find funds tied to the portfolio
        funds_for_portfolio = []
        total_mv = Dezimal(0)
        if portfolio is not None and ProductType.FUND in gp.products:
            fund_inv: FundInvestments = gp.products[ProductType.FUND]
            for f in fund_inv.entries:
                if getattr(f, "portfolio", None) is not None and getattr(
                    f.portfolio, "id", None
                ) == getattr(portfolio, "id", None):
                    funds_for_portfolio.append(f)
                    total_mv = total_mv + (f.market_value or Dezimal(0))
        # If we can distribute, do it proportionally; otherwise fallback to account cash
        if portfolio is not None and funds_for_portfolio and total_mv > Dezimal(0):
            for f in funds_for_portfolio:
                weight = (f.market_value or Dezimal(0)) / total_mv
                inc = total * weight
                f.initial_investment = f.initial_investment + inc
                f.market_value = f.market_value + inc
            # Update portfolio totals
            portfolio.initial_investment = (
                portfolio.initial_investment or Dezimal(0)
            ) + total
            portfolio.market_value = (portfolio.market_value or Dezimal(0)) + total
            return
        # Fallback: add to related account cash as before
        acc_match.total = acc_match.total + total

    def _apply_crypto_contribution(
        self, gp: GlobalPosition, target: Optional[str], total: Dezimal
    ) -> None:
        if not target or ProductType.CRYPTO not in gp.products:
            return
        wallets: CryptoCurrencies = gp.products[ProductType.CRYPTO]
        norm_target = target.upper()
        for wallet in wallets.entries:
            for asset in getattr(wallet, "assets", []):
                symbol = getattr(asset, "symbol", None)
                contract = getattr(asset, "contract_address", None)
                match_symbol = symbol is not None and symbol.upper() == norm_target
                match_contract = contract is not None and contract == target
                if not (match_symbol or match_contract):
                    continue
                base_init = asset.initial_investment or Dezimal(0)
                base_mv = asset.market_value or Dezimal(0)
                current_amount = asset.amount or Dezimal(0)
                unit_price: Optional[Dezimal] = None
                if asset.market_value and asset.amount and asset.amount > Dezimal(0):
                    unit_price = asset.market_value / asset.amount
                asset.initial_investment = base_init + total
                asset.market_value = base_mv + total
                if unit_price and unit_price > Dezimal(0):
                    amount_inc = total / unit_price
                    asset.amount = current_amount + amount_inc
                return

    # ---------- Liquidation helpers ----------
    def _preferred_account(self, gp: GlobalPosition, currency: str):
        if ProductType.ACCOUNT not in gp.products:
            return None
        accounts: Accounts = gp.products[ProductType.ACCOUNT]
        priority = [
            AccountType.VIRTUAL_WALLET,
            AccountType.CHECKING,
            AccountType.BROKERAGE,
            AccountType.SAVINGS,
        ]
        # First try same currency
        by_type = {t: [] for t in priority}
        for acc in accounts.entries:
            if acc.currency == currency and acc.type in by_type:
                by_type[acc.type].append(acc)
        for t in priority:
            if by_type[t]:
                return by_type[t][0]
        # Fallback any currency
        by_type_any = {t: [] for t in priority}
        for acc in accounts.entries:
            if acc.type in by_type_any:
                by_type_any[acc.type].append(acc)
        for t in priority:
            if by_type_any[t]:
                return by_type_any[t][0]
        return None

    def _add_cash_to_account_or_delta(
        self,
        gp: GlobalPosition,
        currency: str,
        amount: Dezimal,
        cash_delta: Dict[str, Dezimal],
    ) -> None:
        acc = self._preferred_account(gp, currency)
        if acc is not None:
            acc.total = acc.total + amount
        else:
            cash_delta[currency] = cash_delta.get(currency, Dezimal(0)) + amount

    def _liquidate_maturing_investments(
        self,
        forecast_positions: Dict[str, GlobalPosition],
        target: date,
        withholding_rate: Dezimal,
        cash_delta: Dict[str, Dezimal],
    ) -> None:
        for gp in forecast_positions.values():
            self._liquidate_deposits(gp, target, withholding_rate, cash_delta)
            self._liquidate_factoring(gp, target, withholding_rate, cash_delta)
            self._liquidate_recf(gp, target, withholding_rate, cash_delta)
            self._liquidate_alternatives(gp, target, withholding_rate, cash_delta)

    def _net_profit(
        self, profit: Optional[Dezimal], withholding_rate: Dezimal
    ) -> Dezimal:
        if profit is None or profit <= Dezimal(0):
            return Dezimal(0)
        return profit * (Dezimal(1) - withholding_rate)

    def _liquidate_deposits(
        self,
        gp: GlobalPosition,
        target: date,
        withholding_rate: Dezimal,
        cash_delta: Dict[str, Dezimal],
    ) -> None:
        if ProductType.DEPOSIT not in gp.products:
            return
        deposits: Deposits = gp.products[ProductType.DEPOSIT]
        remaining: list = []
        for d in deposits.entries:
            if d.maturity and d.maturity <= target:
                profit = (
                    d.expected_interests
                    if d.expected_interests is not None
                    else Dezimal(0)
                )
                payout = d.amount + self._net_profit(profit, withholding_rate)
                self._add_cash_to_account_or_delta(gp, d.currency, payout, cash_delta)
            else:
                remaining.append(d)
        deposits.entries = remaining

    def _liquidate_factoring(
        self,
        gp: GlobalPosition,
        target: date,
        withholding_rate: Dezimal,
        cash_delta: Dict[str, Dezimal],
    ) -> None:
        if ProductType.FACTORING not in gp.products:
            return
        factoring: FactoringInvestments = gp.products[ProductType.FACTORING]
        remaining: list = []
        for f in factoring.entries:
            if f.maturity and f.maturity <= target:
                # Prefer profitability; fall back to interest_rate
                rate = None
                if f.profitability is not None:
                    rate = f.profitability
                else:
                    rate = f.interest_rate
                profit = f.amount * rate if rate is not None else Dezimal(0)
                payout = f.amount + self._net_profit(profit, withholding_rate)
                self._add_cash_to_account_or_delta(gp, f.currency, payout, cash_delta)
            else:
                remaining.append(f)
        factoring.entries = remaining

    def _liquidate_recf(
        self,
        gp: GlobalPosition,
        target: date,
        withholding_rate: Dezimal,
        cash_delta: Dict[str, Dezimal],
    ) -> None:
        if ProductType.REAL_ESTATE_CF not in gp.products:
            return
        recf: RealEstateCFInvestments = gp.products[ProductType.REAL_ESTATE_CF]
        remaining: list = []
        for r in recf.entries:
            effective_maturity = (
                r.extended_maturity
                if r.extended_maturity and r.extended_maturity > r.maturity
                else r.maturity
            )
            if effective_maturity <= target:
                rate = (
                    r.profitability if r.profitability is not None else r.interest_rate
                )
                profit = r.amount * rate if rate is not None else Dezimal(0)
                payout = r.amount + self._net_profit(profit, withholding_rate)
                self._add_cash_to_account_or_delta(gp, r.currency, payout, cash_delta)
            else:
                remaining.append(r)
        recf.entries = remaining

    def _liquidate_alternatives(
        self,
        gp: GlobalPosition,
        target: date,
        withholding_rate: Dezimal,
        cash_delta: Dict[str, Dezimal],
    ) -> None:
        if ProductType.ALTERNATIVE not in gp.products:
            return
        alternatives: AlternativeInvestments = gp.products[ProductType.ALTERNATIVE]
        remaining: list = []
        for a in alternatives.entries:
            if (
                a.structure == AlternativeStructure.LENDING
                and a.maturity
                and a.maturity <= target
            ):
                profit = a.interest_since(date.today())
                payout = a.pending_amount + self._net_profit(profit, withholding_rate)
                self._add_cash_to_account_or_delta(gp, a.currency, payout, cash_delta)
            else:
                remaining.append(a)
        alternatives.entries = remaining

    # ---------- Loans ----------
    def _amortize_standalone_loans(
        self,
        forecast_positions: Dict[str, GlobalPosition],
        linked_hashes: set[str],
        target: date,
        today: date,
    ) -> None:
        for entity_id, gp in forecast_positions.items():
            if ProductType.LOAN not in gp.products:
                continue
            loans: Loans = gp.products[ProductType.LOAN]
            for loan in loans.entries:
                loan_hash = loan.hash or loan.compute_hash(entity_id)
                if loan_hash in linked_hashes:
                    continue
                payments = self._loan_calculator.payments(
                    LoanPaymentsParams(
                        installment=loan.current_installment,
                        frequency=INSTALLMENT_TO_FLOW_FREQ[loan.installment_frequency],
                        start=loan.creation,
                        end=loan.maturity,
                        principal_outstanding=loan.principal_outstanding,
                        installment_interests=loan.installment_interests,
                        interest_rate=loan.interest_rate,
                        interest_type=loan.interest_type,
                        euribor_rate=loan.euribor_rate,
                        fixed_years=loan.fixed_years,
                        fixed_interest_rate=loan.fixed_interest_rate,
                    ),
                    today,
                    target,
                )
                if payments:
                    loan.principal_outstanding = payments[-1].outstanding
                    loan.principal_paid = loan.loan_amount - loan.principal_outstanding

    # ---------- Monthly revaluation and contributions ----------
    def _contribution_dates(
        self, contribution: PeriodicContribution, target: date
    ) -> list[date]:
        return list(
            payment_dates(
                contribution.since,
                CONTRIBUTION_TO_FLOW_FREQ[contribution.frequency],
                contribution.until,
                date.today(),
                target,
            )
        )

    def _apply_monthly_revaluation_to_equities(
        self, gp: GlobalPosition, monthly_rate: Dezimal
    ) -> None:
        factor = Dezimal(1) + monthly_rate
        if ProductType.STOCK_ETF in gp.products:
            stock_inv: StockInvestments = gp.products[ProductType.STOCK_ETF]
            for s in stock_inv.entries:
                s.market_value = s.market_value * factor
        if ProductType.FUND in gp.products:
            fund_inv: FundInvestments = gp.products[ProductType.FUND]
            for f in fund_inv.entries:
                f.market_value = f.market_value * factor

    async def _simulate_monthly_revaluation_and_contributions(
        self,
        forecast_positions: Dict[str, GlobalPosition],
        target: date,
        avg_increase: Dezimal,
        cash_delta: Dict[str, Dezimal],
        excluded_entities: Optional[list[UUID]],
    ) -> None:
        monthly_rate = avg_increase / Dezimal(12)
        # Build contributions map once
        contrib_map = await self._auto_contributions_port.get_all_grouped_by_entity(
            ContributionQueryRequest(excluded_entities=excluded_entities)
        )
        # Precompute occurrences per entity
        per_entity_occurrences: dict[
            str, list[tuple[PeriodicContribution, list[date]]]
        ] = {}
        for entity, contribs in contrib_map.items():
            entity_id = str(entity.id)
            occs: list[tuple[PeriodicContribution, list[date]]] = []
            for pc in contribs.periodic:
                if not pc.active:
                    continue
                dates = self._contribution_dates(pc, target)
                if dates:
                    occs.append((pc, dates))
            per_entity_occurrences[entity_id] = occs

        # Iterate month by month
        today = date.today()
        steps = self._months_until(target)
        prev_boundary = today
        cur_boundary = today
        for _ in range(max(0, steps)):
            cur_boundary = cur_boundary + relativedelta(months=1)
            for entity_id, gp in forecast_positions.items():
                # Apply contributions due within (prev_boundary, cur_boundary]
                occs = per_entity_occurrences.get(entity_id, [])
                for pc, dates in occs:
                    for d in dates:
                        if prev_boundary < d <= cur_boundary:
                            total = pc.amount
                            self._apply_contribution_to_position(
                                gp, pc.target_type, pc.target, total
                            )
                            cash_delta[pc.currency] = (
                                cash_delta.get(pc.currency, Dezimal(0)) - total
                            )
                # After contributions, apply monthly revaluation to equities
                self._apply_monthly_revaluation_to_equities(gp, monthly_rate)
            prev_boundary = cur_boundary

    # ---------- Portfolio sync helper ----------
    def _sync_fund_portfolios(self, gp: GlobalPosition) -> None:
        if (
            ProductType.FUND_PORTFOLIO not in gp.products
            or ProductType.FUND not in gp.products
        ):
            return
        portfolios: FundPortfolios = gp.products[ProductType.FUND_PORTFOLIO]
        fund_inv: FundInvestments = gp.products[ProductType.FUND]
        sums: dict[Optional[str], tuple[Dezimal, Dezimal]] = {}
        for f in fund_inv.entries:
            pid = getattr(getattr(f, "portfolio", None), "id", None)
            if pid is None:
                continue
            init = f.initial_investment or Dezimal(0)
            mv = f.market_value or Dezimal(0)
            if pid in sums:
                pi, pm = sums[pid]
                sums[pid] = (pi + init, pm + mv)
            else:
                sums[pid] = (init, mv)
        for p in portfolios.entries:
            pid = getattr(p, "id", None)
            if pid in sums:
                init, mv = sums[pid]
                p.initial_investment = init
                p.market_value = mv

    # ---------- Core execute ----------
    async def execute(self, request: ForecastRequest) -> ForecastResult:
        target = request.target_date
        today = date.today()
        if target <= today:
            raise ValueError("target_date must be in the future")
        if not Dezimal(0) <= request.interest_withholding_rate <= Dezimal(1):
            raise ValueError("interest_withholding_rate must be between 0 and 1")

        positions_by_entity = await self._position_port.get_last_grouped_by_entity()
        forecast_positions: Dict[str, GlobalPosition] = {}
        for entity, position in positions_by_entity.items():
            forecast_positions[str(entity.id)] = deepcopy(position)

        real_estate = await self._get_real_estate()
        # Cash delta (exclude linked periodic flows)
        cash_delta: Dict[str, Dezimal] = await self._build_cash_delta_from_flows(
            target, real_estate
        )
        re_equity = await self._project_real_estate(
            real_estate, target, request.include_real_estate_taxes, cash_delta
        )

        # Contributions + revaluation path
        disabled_entities = [
            e.id for e in await self._entity_port.get_disabled_entities()
        ]
        if (
            request.avg_annual_market_increase is not None
            and request.avg_annual_market_increase > Dezimal(0)
        ):
            await self._simulate_monthly_revaluation_and_contributions(
                forecast_positions,
                target,
                request.avg_annual_market_increase,
                cash_delta,
                disabled_entities,
            )
        else:
            await self._apply_auto_contributions(
                target, forecast_positions, disabled_entities, cash_delta
            )

        # Liquidate matured investments
        self._liquidate_maturing_investments(
            forecast_positions, target, request.interest_withholding_rate, cash_delta
        )

        # Amortize standalone loans (linked mortgages are handled via real estate equity)
        linked_hashes = {h for estate in real_estate for h in estate.linked_loan_hashes}
        self._amortize_standalone_loans(
            forecast_positions, linked_hashes, target, today
        )

        # Keep portfolio totals in sync
        for gp in forecast_positions.values():
            self._sync_fund_portfolios(gp)

        cash_delta_list = [
            CashDelta(currency=k, amount=v) for k, v in cash_delta.items()
        ]

        crypto_appreciation = _calculate_value_increase(
            date.today(), target, request.avg_annual_crypto_increase
        )
        commodity_appreciation = _calculate_value_increase(
            date.today(), target, request.avg_annual_commodity_increase
        )

        return ForecastResult(
            target_date=target,
            positions=EntitiesPosition(
                positions={k: [v] for k, v in forecast_positions.items()}
            ),
            cash_delta=cash_delta_list,
            real_estate=re_equity,
            crypto_appreciation=crypto_appreciation,
            commodity_appreciation=commodity_appreciation,
        )
