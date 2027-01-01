from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict
from uuid import UUID

from dateutil.tz import tzlocal

from domain.crypto import (
    CryptoAsset,
    CryptoCurrencyType,
    normalize_contract_address,
)
from domain.dezimal import Dezimal
from domain.exception.exceptions import MissingFieldsError
from domain.fetch_record import DataSource
from domain.manual_entry_options import (
    AmountChangeKind,
    ManualAmountChange,
    ManualEntryOptions,
    ManualPurchase,
    ManualShareChange,
    ShareChangeKind,
)
from domain.global_position import (
    Account,
    Accounts,
    AccountType,
    AlternativeDetail,
    AlternativeInfo,
    AlternativeInterestPayment,
    AlternativeInvestments,
    AlternativeState,
    AlternativeStructure,
    AlternativeValueSource,
    AssetType,
    Card,
    Cards,
    CardType,
    CreditDetail,
    Credits,
    Crowdlending,
    CryptoCurrencies,
    CryptoCurrencyPosition,
    CryptoCurrencyWallet,
    Deposit,
    Deposits,
    EquityType,
    FactoringDetail,
    FactoringInvestments,
    FundDetail,
    FundInvestments,
    FundPortfolio,
    FundPortfolios,
    FundType,
    InterestType,
    InstallmentFrequency,
    Loan,
    Loans,
    LoanType,
    ManualEntryData,
    ProductPositions,
    ProductType,
    RealEstateCFDetail,
    RealEstateCFInvestments,
    StockDetail,
    StockInvestments,
)
from domain.instrument_issuer import resolve_issuer


def _uuid(value: Any):
    if value is None:
        return None
    try:
        return UUID(str(value))
    except Exception:
        return None


def _dez(value: Any, round_digits: int | None = None):
    if value is None:
        return None
    d = Dezimal(str(value))
    if round_digits is not None:
        d = round(d, round_digits)
    return d


def _date(value: Any):
    if value is None:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    if isinstance(value, datetime):
        return value.date()
    raise ValueError(f"Invalid date value: {value}")


def _dt(value: Any):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=tzlocal())
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    raise ValueError(f"Invalid datetime value: {value}")


def _map_manual_data(entry: dict) -> ManualEntryData:
    return ManualEntryData(
        tracker_key=entry.get("tracker_key"),
        track=bool(entry.get("track", False)),
    )


def _map_accounts(entries: list[dict]) -> Accounts:
    result = []
    for e in entries:
        for req in ("total", "currency", "type"):
            if req not in e:
                raise MissingFieldsError([req])
        result.append(
            Account(
                id=_uuid(e.get("id")),
                total=_dez(e["total"]),
                currency=e["currency"],
                type=AccountType(e["type"]),
                name=e.get("name"),
                iban=e.get("iban"),
                interest=_dez(e.get("interest"), 6),
                retained=_dez(e.get("retained")),
                pending_transfers=_dez(e.get("pending_transfers")),
                source=DataSource.MANUAL,
            )
        )
    return Accounts(result)


def _map_cards(entries: list[dict]) -> Cards:
    result = []
    for e in entries:
        for req in ("currency", "type", "used"):
            if req not in e:
                raise MissingFieldsError([req])
        result.append(
            Card(
                id=_uuid(e.get("id")),
                currency=e["currency"],
                type=CardType(e["type"]),
                used=_dez(e["used"]),
                active=bool(e["active"]) if e.get("active") is not None else True,
                limit=_dez(e.get("limit")),
                name=e.get("name"),
                ending=e.get("ending"),
                related_account=_uuid(e.get("related_account")),
                source=DataSource.MANUAL,
            )
        )
    return Cards(result)


def _map_fund_portfolios(entries: list[dict]) -> FundPortfolios:
    result = []
    for e in entries:
        result.append(
            FundPortfolio(
                id=_uuid(e.get("id")),
                name=e.get("name"),
                currency=e.get("currency"),
                initial_investment=_dez(e.get("initial_investment")),
                market_value=_dez(e.get("market_value")),
                account_id=_uuid(e.get("account_id")),
                source=DataSource.MANUAL,
            )
        )
    return FundPortfolios(result)


def _map_funds(entries: list[dict]) -> FundInvestments:
    result = []
    for e in entries:
        for req in ("name", "isin", "shares", "currency", "manual_data"):
            if req not in e:
                raise MissingFieldsError([req])
        portfolio_data = e.get("portfolio")
        portfolio = None
        if isinstance(portfolio_data, dict):
            portfolio = FundPortfolio(
                id=_uuid(portfolio_data.get("id")),
                name=portfolio_data.get("name"),
                currency=portfolio_data.get("currency"),
                initial_investment=_dez(portfolio_data.get("initial_investment")),
                market_value=_dez(portfolio_data.get("market_value")),
                source=DataSource.MANUAL,
            )
        init_inv = _dez(e.get("initial_investment"))
        avg_buy = _dez(e.get("average_buy_price"))
        market_value = _dez(e.get("market_value")) or Dezimal(0)
        result.append(
            FundDetail(
                id=_uuid(e.get("id")),
                name=e["name"],
                isin=e["isin"],
                market=e.get("market"),
                shares=_dez(e["shares"]),
                initial_investment=init_inv,
                average_buy_price=avg_buy,
                market_value=market_value,
                currency=e["currency"],
                type=FundType(e["type"]),
                asset_type=AssetType(e.get("asset_type"))
                if e.get("asset_type")
                else None,
                portfolio=portfolio,
                manual_data=_map_manual_data(e["manual_data"]),
                issuer=resolve_issuer(None, e.get("name")),
                source=DataSource.MANUAL,
            )
        )
    return FundInvestments(result)


def _map_real_estate_cf(entries: list[dict]) -> RealEstateCFInvestments:
    result = []
    for e in entries:
        for req in (
            "name",
            "amount",
            "pending_amount",
            "currency",
            "interest_rate",
            "start",
            "maturity",
            "type",
            "state",
        ):
            if req not in e:
                raise MissingFieldsError([req])
        result.append(
            RealEstateCFDetail(
                id=_uuid(e.get("id")),
                name=e["name"],
                amount=_dez(e["amount"]),
                pending_amount=_dez(e["pending_amount"]),
                currency=e["currency"],
                interest_rate=_dez(e["interest_rate"], 6),
                start=_dt(e["start"]),
                maturity=_date(e["maturity"]),
                type=e["type"],
                business_type=e.get("business_type", ""),
                state=e["state"],
                extended_maturity=_date(e.get("extended_maturity")),
                extended_interest_rate=_dez(e.get("extended_interest_rate"), 6)
                if e.get("extended_interest_rate")
                else None,
                source=DataSource.MANUAL,
            )
        )
    return RealEstateCFInvestments(result)


def _map_alternative_info(raw: dict | None) -> AlternativeInfo | None:
    if not raw:
        return None
    info = AlternativeInfo(
        shares=_dez(raw.get("shares")),
        entry_company_value=_dez(raw.get("entry_company_value")),
        company_value=_dez(raw.get("company_value")),
        tax_relief=bool(raw.get("tax_relief", False)),
        variable_interest=bool(raw.get("variable_interest", False)),
        interest_payment=AlternativeInterestPayment(raw["interest_payment"])
        if raw.get("interest_payment")
        else None,
    )
    return info if info != AlternativeInfo() else None


def _map_alternatives(entries: list[dict]) -> AlternativeInvestments:
    result = []
    for e in entries:
        for req in ("name", "structure", "category", "amount", "currency", "start"):
            if e.get(req) in (None, ""):
                raise MissingFieldsError([req])
        value = _dez(e.get("market_value"))
        result.append(
            AlternativeDetail(
                id=_uuid(e.get("id")),
                key=e.get("key"),
                name=e["name"],
                structure=AlternativeStructure(e["structure"]),
                category=e["category"],
                state=AlternativeState(e.get("state") or AlternativeState.ACTIVE),
                amount=_dez(e["amount"]),
                pending_amount=_dez(e.get("pending_amount")),
                market_value=value,
                value_source=AlternativeValueSource.COST
                if value is None
                else AlternativeValueSource.VALUATION,
                currency=e["currency"],
                start=_dt(e["start"]),
                interest_rate=_dez(e.get("interest_rate"), 6),
                maturity=_date(e.get("maturity") or None),
                info=_map_alternative_info(e.get("info")),
                source=DataSource.MANUAL,
            )
        )
    return AlternativeInvestments(result)


def _map_factoring(entries: list[dict]) -> FactoringInvestments:
    result = []
    for e in entries:
        for req in (
            "name",
            "amount",
            "currency",
            "interest_rate",
            "maturity",
            "type",
            "state",
            "start",
        ):
            if req not in e:
                raise MissingFieldsError([req])
        result.append(
            FactoringDetail(
                id=_uuid(e.get("id")),
                name=e["name"],
                amount=_dez(e["amount"]),
                currency=e["currency"],
                interest_rate=_dez(e["interest_rate"], 6),
                start=_dt(e["start"]),
                maturity=_date(e["maturity"]),
                type=e["type"],
                state=e["state"],
                late_interest_rate=_dez(e.get("late_interest_rate"), 6)
                if e.get("late_interest_rate")
                else None,
                source=DataSource.MANUAL,
            )
        )
    return FactoringInvestments(result)


def _map_deposits(entries: list[dict]) -> Deposits:
    result = []
    for e in entries:
        for req in (
            "name",
            "amount",
            "currency",
            "interest_rate",
            "creation",
            "maturity",
        ):
            if req not in e:
                raise MissingFieldsError([req])
        result.append(
            Deposit(
                id=_uuid(e.get("id")),
                name=e["name"],
                amount=_dez(e["amount"]),
                currency=e["currency"],
                interest_rate=_dez(e["interest_rate"], 6),
                creation=_dt(e["creation"]),
                maturity=_date(e["maturity"]),
                source=DataSource.MANUAL,
            )
        )
    return Deposits(result)


def _map_loans(entries: list[dict]) -> Loans:
    result = []
    for e in entries:
        for req in (
            "type",
            "currency",
            "current_installment",
            "interest_rate",
            "loan_amount",
            "creation",
            "maturity",
            "principal_outstanding",
        ):
            if req not in e:
                raise MissingFieldsError([req])
        result.append(
            Loan(
                id=_uuid(e.get("id")),
                type=LoanType(e["type"]),
                currency=e["currency"],
                current_installment=_dez(e["current_installment"]),
                interest_rate=_dez(e["interest_rate"], 6),
                loan_amount=_dez(e["loan_amount"]),
                creation=_date(e["creation"]),
                maturity=_date(e["maturity"]),
                principal_outstanding=_dez(e["principal_outstanding"]),
                interest_type=InterestType(e.get("interest_type", InterestType.FIXED)),
                installment_frequency=InstallmentFrequency(
                    e.get("installment_frequency", InstallmentFrequency.MONTHLY)
                ),
                installment_interests=_dez(e.get("installment_interests")),
                fixed_interest_rate=_dez(e.get("fixed_interest_rate"), 6),
                euribor_rate=_dez(e.get("euribor_rate"), 6),
                fixed_years=e.get("fixed_years"),
                name=e.get("name"),
                unpaid=_dez(e.get("unpaid")),
                manual_data=_map_manual_data(e["manual_data"])
                if e.get("manual_data")
                else None,
                source=DataSource.MANUAL,
            )
        )
    return Loans(result)


def _map_stocks(entries: list[dict]) -> StockInvestments:
    result = []
    for e in entries:
        for req in (
            "name",
            "ticker",
            "isin",
            "shares",
            "currency",
            "type",
            "manual_data",
        ):
            if req not in e:
                raise MissingFieldsError([req])
        init_inv = _dez(e.get("initial_investment"))
        avg_buy = _dez(e.get("average_buy_price"))
        market_value = _dez(e.get("market_value")) or Dezimal(0)
        equity_type = EquityType(e["type"])
        issuer = (
            resolve_issuer(None, e.get("name"))
            if equity_type == EquityType.ETF
            else None
        )
        result.append(
            StockDetail(
                id=_uuid(e.get("id")),
                name=e["name"],
                ticker=e["ticker"],
                isin=e["isin"],
                market=e.get("market", ""),
                shares=_dez(e["shares"]),
                initial_investment=init_inv,
                average_buy_price=avg_buy,
                market_value=market_value,
                currency=e["currency"],
                type=equity_type,
                subtype=e.get("subtype"),
                manual_data=_map_manual_data(e["manual_data"]),
                issuer=issuer,
                source=DataSource.MANUAL,
            )
        )
    return StockInvestments(result)


def _wallet_assets(entries: list[dict]) -> list[dict]:
    """Coins come inside the only wallet a hand-kept position has."""
    return entries[0].get("assets") or [] if entries else []


def _map_crypto(entries: list[dict]) -> CryptoCurrencies:
    entries = _wallet_assets(entries)
    assets = []
    for e in entries:
        for req in ("symbol", "name", "amount", "type", "market_value", "currency"):
            if req not in e:
                raise MissingFieldsError([req])

        crypto_asset_data = e.get("crypto_asset")
        if not crypto_asset_data:
            raise MissingFieldsError(["crypto_asset"])

        external_ids = crypto_asset_data.get("external_ids") or {}
        # coins recorded by older versions may have none, and their entries
        # have to be saved along with the rest
        if not e.get("id") and not any(v is not None for v in external_ids.values()):
            raise MissingFieldsError(
                ["crypto_asset.external_ids with at least one non-null entry"]
            )

        crypto_asset = CryptoAsset(
            name=crypto_asset_data.get("name", ""),
            symbol=crypto_asset_data.get("symbol"),
            icon_urls=crypto_asset_data.get("icon_urls"),
            external_ids=external_ids,
        )

        init_inv = _dez(e.get("initial_investment"))
        avg_buy = _dez(e.get("average_buy_price"))
        inv_currency = e.get("investment_currency")

        position = CryptoCurrencyPosition(
            id=_uuid(e.get("id")),
            symbol=e["symbol"],
            amount=_dez(e["amount"]),
            type=CryptoCurrencyType(e["type"]),
            name=e.get("name"),
            crypto_asset=crypto_asset,
            market_value=_dez(e["market_value"]),
            currency=e["currency"],
            contract_address=normalize_contract_address(e.get("contract_address")),
            initial_investment=init_inv,
            average_buy_price=avg_buy,
            investment_currency=inv_currency,
            source=DataSource.MANUAL,
        )

        assets.append(position)

    wallet = CryptoCurrencyWallet(
        assets=assets,
    )

    return CryptoCurrencies([wallet])


def _map_crowdlending(entries: list[dict]) -> Crowdlending:
    if not entries:
        raise MissingFieldsError(["crowdlending entry"])
    e = entries[0]
    return Crowdlending(
        id=_uuid(e.get("id")),
        total=_dez(e.get("total")),
        weighted_interest_rate=_dez(e.get("weighted_interest_rate")),
        currency=e.get("currency"),
        distribution=e.get("distribution"),
        entries=[],
    )


def _map_credits(entries: list[dict]) -> Credits:
    result = []
    for e in entries:
        for req in ("currency", "credit_limit", "drawn_amount", "interest_rate"):
            if req not in e:
                raise MissingFieldsError([req])
        result.append(
            CreditDetail(
                id=_uuid(e.get("id")),
                currency=e["currency"],
                credit_limit=_dez(e["credit_limit"]),
                drawn_amount=_dez(e["drawn_amount"]),
                interest_rate=_dez(e["interest_rate"], 6),
                name=e.get("name"),
                pledged_amount=_dez(e.get("pledged_amount")),
                creation=_date(e["creation"]) if e.get("creation") else None,
                source=DataSource.MANUAL,
            )
        )
    return Credits(result)


_MAPPER_DISPATCH = {
    ProductType.ACCOUNT: _map_accounts,
    ProductType.CARD: _map_cards,
    ProductType.FUND_PORTFOLIO: _map_fund_portfolios,
    ProductType.FUND: _map_funds,
    ProductType.REAL_ESTATE_CF: _map_real_estate_cf,
    ProductType.FACTORING: _map_factoring,
    ProductType.ALTERNATIVE: _map_alternatives,
    ProductType.DEPOSIT: _map_deposits,
    ProductType.LOAN: _map_loans,
    ProductType.STOCK_ETF: _map_stocks,
    ProductType.CROWDLENDING: _map_crowdlending,
    ProductType.CRYPTO: _map_crypto,
    ProductType.CREDIT: _map_credits,
}


def map_manual_products(raw_products: Dict[str, Any] | None) -> ProductPositions:
    products: ProductPositions = {}
    if not raw_products:
        return products
    for key, value in raw_products.items():
        try:
            ptype = ProductType(key)
        except ValueError:
            continue
        if value is None:
            continue
        if (
            isinstance(value, dict)
            and "entries" in value
            and isinstance(value["entries"], list)
        ):
            entries_payload = value["entries"]
        elif isinstance(value, list):
            entries_payload = value
        elif isinstance(value, dict):
            entries_payload = [value]
        else:
            raise ValueError(f"Unsupported payload shape for product '{ptype.value}'")
        mapper = _MAPPER_DISPATCH.get(ptype)
        if not mapper:
            continue
        products[ptype] = mapper(entries_payload)
    return products


def _map_purchase(raw: dict) -> ManualPurchase:
    received = bool(raw.get("received", False))
    # what was received has no price to tell when the day's is not known
    for req in ("date", "shares") if received else ("date", "shares", "price"):
        if raw.get(req) in (None, ""):
            raise MissingFieldsError([f"tx_options.purchases.{req}"])
    return ManualPurchase(
        date=_date(raw["date"]),
        shares=_dez(raw["shares"]),
        price=_dez(raw.get("price")) or Dezimal(0),
        fees=_dez(raw.get("fees")) or Dezimal(0),
        # what was paid, when typed rather than shares times price
        amount=_dez(raw.get("amount")) if raw.get("amount") not in (None, "") else None,
        received=received,
    )


def _map_share_change(raw: dict) -> ManualShareChange:
    kind = ShareChangeKind(raw.get("kind", ShareChangeKind.CORRECTION.value))
    if kind == ShareChangeKind.TRADE:
        for req in ("date", "price"):
            if raw.get(req) in (None, ""):
                raise MissingFieldsError([f"tx_options.share_change.{req}"])
    elif kind == ShareChangeKind.REWARD and raw.get("date") in (None, ""):
        raise MissingFieldsError(["tx_options.share_change.date"])
    return ManualShareChange(
        kind=kind,
        date=_date(raw["date"]) if raw.get("date") else None,
        price=_dez(raw.get("price")),
        fees=_dez(raw.get("fees")) or Dezimal(0),
    )


def _map_amount_change(raw: dict) -> ManualAmountChange:
    return ManualAmountChange(
        kind=AmountChangeKind(raw.get("kind", AmountChangeKind.CORRECTION.value)),
        date=_date(raw.get("date") or None),
    )


def _map_entry_options(raw: Any) -> ManualEntryOptions | None:
    if not isinstance(raw, dict):
        return None
    share_change = raw.get("share_change")
    amount_change = raw.get("amount_change")
    return ManualEntryOptions(
        create_transactions=bool(raw.get("create_transactions", True)),
        purchases=[_map_purchase(p) for p in raw.get("purchases") or []],
        share_change=_map_share_change(share_change)
        if isinstance(share_change, dict)
        else None,
        amount_change=_map_amount_change(amount_change)
        if isinstance(amount_change, dict)
        else None,
    )


def map_manual_entry_options(
    raw_products: Dict[str, Any] | None,
) -> dict[ProductType, list[ManualEntryOptions | None]]:
    """The ``tx_options`` each entry carries, aligned with the mapped entries."""
    options: dict[ProductType, list[ManualEntryOptions | None]] = {}
    if not raw_products:
        return options
    for key, value in raw_products.items():
        try:
            ptype = ProductType(key)
        except ValueError:
            continue
        if isinstance(value, dict) and isinstance(value.get("entries"), list):
            entries = value["entries"]
        elif isinstance(value, list):
            entries = value
        else:
            continue
        if ptype == ProductType.CRYPTO:
            entries = _wallet_assets(entries)
        mapped = [
            _map_entry_options(e.get("tx_options")) if isinstance(e, dict) else None
            for e in entries
        ]
        if any(item is not None for item in mapped):
            options[ptype] = mapped
    return options
