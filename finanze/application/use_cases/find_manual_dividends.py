import logging
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Optional
from uuid import UUID

from application.ports.config_port import ConfigPort
from application.ports.discarded_suggestion_port import DiscardedSuggestionPort
from application.ports.dividend_withholding_rules_port import (
    DividendWithholdingRulesPort,
)
from application.ports.historic_exchange_rate_provider import (
    HistoricExchangeRateProvider,
)
from application.ports.instrument_history_provider import InstrumentHistoryProvider
from application.ports.instrument_price_history_port import InstrumentPriceHistoryPort
from application.ports.transaction_port import TransactionPort
from application.use_cases.instrument_history_common import InstrumentHistoryLoader
from application.use_cases.manual_holdings_common import (
    ManualHolding,
    ManualHoldingLedger,
    instrument_of,
    local_day,
    share_counts,
    today,
    trade_of,
)
from dateutil.relativedelta import relativedelta
from domain.dezimal import Dezimal
from domain.dividend_withholding import (
    DividendPayer,
    DividendWithholdingRules,
    PayerKind,
    WithholdingEstimate,
)
from domain.dividends import (
    DIVIDEND_PRODUCT_TYPES,
    UNKNOWN_HISTORY_YEARS,
    DividendSearchStatus,
    DividendSuggestion,
    FindManualDividendsRequest,
    HeldShares,
    ManualDividends,
    dividends_dated,
    ex_date_of_ref,
    recorded_dividends,
    retention_rate,
)
from domain.exception.exceptions import InstrumentProviderUnavailable
from domain.exchange_rate import HistoricExchangeRates
from domain.fetch_record import DataSource
from domain.global_position import EquityType, FundType
from domain.instrument import InstrumentDataRequest
from domain.instrument_history import InstrumentDividend, InstrumentDividends
from domain.manual_holding_entries import (
    HOLDING_TX_CLASSES,
    HoldingEntry,
    HoldingTx,
    tx_asset_key,
)
from domain.manual_holdings import (
    HoldingHistory,
    HoldingRecord,
    SuggestionKind,
)
from domain.manual_lots import split_factor_from
from domain.money import round_money, round_shares
from domain.settings import SettingsSection
from domain.splits import records_once_split, splits_in_purchases
from domain.trade_matching import quantity_dust, quantity_slack
from domain.transactions import FundTx, StockTx, TxType
from domain.use_cases.find_manual_dividends import FindManualDividends


_PAYER_KINDS = {
    EquityType.STOCK: PayerKind.STOCK,
    EquityType.ETF: PayerKind.FUND,
    FundType.MUTUAL_FUND: PayerKind.FUND,
}


@dataclass
class _EntityTransactions:
    # hand-entered ones of the holding
    of_holding: list[HoldingTx]
    # dividends of the asset, whatever they come from
    dividends: list[HoldingTx]
    # the other hand-entered dividends of the entity
    other_dividends: list[HoldingTx]


def _known_rate(tx: HoldingTx) -> Optional[Dezimal]:
    # nothing withheld is only sure in the ones recorded from a suggestion:
    # elsewhere zero is also what is left when nobody says it
    if tx.retentions == 0 and not ex_date_of_ref(tx.ref):
        return None
    return retention_rate(tx.amount, tx.retentions, tx.currency)


def _last_first(dividends: list[HoldingTx]) -> list[HoldingTx]:
    """The ones that say what was withheld."""
    known = [tx for tx in dividends if _known_rate(tx) is not None]
    return sorted(known, key=lambda tx: tx.date, reverse=True)


def _with_kind(tx: HoldingTx, entry: HoldingEntry) -> HoldingTx:
    """The transaction form does not ask whether it is a share or an ETF."""
    if _kind(tx) is not None:
        return tx
    if isinstance(tx, StockTx):
        return replace(tx, equity_type=entry.type)
    return replace(tx, fund_type=entry.type)


def _kind(asset: HoldingTx | HoldingEntry) -> EquityType | FundType | None:
    if isinstance(asset, StockTx):
        return asset.equity_type
    if isinstance(asset, FundTx):
        return asset.fund_type
    return asset.type


def _payer(asset: HoldingTx | HoldingEntry) -> Optional[DividendPayer]:
    kind = _kind(asset)
    isin = (asset.isin or "").strip().upper()
    if not isin or kind not in _PAYER_KINDS:
        return None
    return DividendPayer(
        isin=isin,
        kind=_PAYER_KINDS[kind],
        name=asset.name or "",
        ticker=getattr(asset, "ticker", None) or "",
    )


class _ExpectedWithholding:
    """What an entity is expected to withhold from the user. When only the user
    can tell in which way it does it, the dividends already known say it."""

    def __init__(
        self,
        rules: DividendWithholdingRules,
        residence: Optional[str],
        entity_id: UUID,
        known: list[HoldingTx],
    ):
        self._rules = rules
        self._residence = residence
        self._entity_id = entity_id
        self._way = self._usual_way(known)

    def of(
        self, asset: HoldingTx | HoldingEntry, day: date
    ) -> list[WithholdingEstimate]:
        ways = self._ways(asset, day)
        return ways if self._way is None or len(ways) < 2 else [ways[self._way]]

    def _ways(
        self, asset: HoldingTx | HoldingEntry, day: date
    ) -> list[WithholdingEstimate]:
        payer = _payer(asset)
        if payer is None or self._residence is None:
            return []
        return self._rules.estimates(self._residence, self._entity_id, payer, day)

    def _usual_way(self, known: list[HoldingTx]) -> Optional[int]:
        for tx in known:
            ways = self._ways(tx, local_day(tx.date))
            as_paid = [index for index, way in enumerate(ways) if _explains(way, tx)]
            if len(ways) > 1 and len(as_paid) == 1:
                return as_paid[0]
        return None


def _explains(estimate: WithholdingEstimate, tx: HoldingTx) -> bool:
    return estimate.explains(tx.amount, tx.retentions, tx.currency)


class FindManualDividendsImpl(FindManualDividends):
    """The dividends a hand-kept stock, ETF or fund paid while it was held and
    that nobody recorded, to be confirmed before they become transactions."""

    def __init__(
        self,
        holding_ledger: ManualHoldingLedger,
        transaction_port: TransactionPort,
        discarded_suggestion_port: DiscardedSuggestionPort,
        instrument_history_provider: InstrumentHistoryProvider,
        instrument_price_history: InstrumentPriceHistoryPort,
        historic_exchange_rate_provider: HistoricExchangeRateProvider,
        dividend_withholding_rules: DividendWithholdingRulesPort,
        config_port: ConfigPort,
    ):
        self._ledger = holding_ledger
        self._transaction_port = transaction_port
        self._discarded = discarded_suggestion_port
        self._provider = instrument_history_provider
        self._price_history = instrument_price_history
        self._history_loader = InstrumentHistoryLoader(
            instrument_history_provider, instrument_price_history
        )
        self._fx = historic_exchange_rate_provider
        self._withholding_rules = dividend_withholding_rules
        self._config_port = config_port
        self._log = logging.getLogger(__name__)

    async def execute(self, request: FindManualDividendsRequest) -> ManualDividends:
        if request.product_type not in DIVIDEND_PRODUCT_TYPES:
            raise ValueError(f"It pays no dividends: {request.product_type.value}")
        holding = await self._ledger.find(
            request.entity_id, request.product_type, request.entry_id
        )
        stored = await self._transactions(holding)
        rules = await self._withholding_rules.get()
        last = self._last_withheld(holding, stored, rules)
        result = ManualDividends(
            status=DividendSearchStatus.DONE,
            retention_rate=_known_rate(last) if last else None,
        )
        instrument = instrument_of(holding)
        if instrument is None:
            result.status = DividendSearchStatus.NOT_IDENTIFIED
            return result

        history = await self._ledger.history(
            holding.entity.id, holding.product_type, holding.asset_key
        )
        if not history.records:
            history = HoldingHistory([HoldingRecord(today(), holding.shares)])
        result.first_recorded = history.first_recorded
        since = self._search_start(history, stored.of_holding)
        result.searched_since = since
        try:
            found = await self._provider_dividends(holding, instrument, since)
        except InstrumentProviderUnavailable:
            self._log.warning("No provider could tell the dividends of a holding")
            result.status = DividendSearchStatus.UNAVAILABLE
            return result
        if found is None:
            result.status = DividendSearchStatus.NOT_IDENTIFIED
            return result
        result.source, result.symbol = found.source, found.symbol
        paid = [
            dividend
            for dividend in found.dividends
            if since <= dividend.ex_date <= today()
            and (dividend.pay_date is None or dividend.pay_date <= today())
        ]
        if not paid:
            return result

        pending = self._not_recorded(paid, stored.dividends)
        result.already_recorded = len(paid) - len(pending)
        if not pending:
            return result
        reported = await self._reported_splits(holding, instrument, since)
        splits = await self._ledger.followed_splits(
            holding.product_type,
            holding.asset_key,
            stored.of_holding,
            history,
            reported,
        )
        counts = share_counts(history, stored.of_holding)
        held = HeldShares(
            replace(history, records=records_once_split(counts, splits)),
            [trade for tx in stored.of_holding if (trade := trade_of(tx))],
            split_factor_from(splits),
            quantity_dust(holding.product_type),
            quantity_slack(holding.product_type),
        )
        already_split = split_factor_from(splits_in_purchases(reported, splits, counts))
        pending = [
            replace(
                dividend,
                amount=round_shares(dividend.amount / already_split(dividend.ex_date)),
            )
            for dividend in pending
        ]
        discarded = dividends_dated(
            paid,
            await self._discarded.get_days(
                SuggestionKind.DIVIDEND,
                holding.entity.id,
                holding.product_type,
                holding.asset_key,
            ),
        )
        expected = _ExpectedWithholding(
            rules,
            await self._residence(request),
            holding.entity.id,
            _last_first(stored.dividends + stored.other_dividends),
        )
        result.retention_as_estimated = last is not None and any(
            _explains(estimate, last)
            for estimate in expected.of(last, local_day(last.date))
        )
        rates = await self._rates(holding.currency, pending)
        for dividend in pending:
            shares = held.before(dividend.ex_date)
            if shares is None:
                result.unknown_shares += 1
                continue
            if shares.shares <= 0:
                continue
            day = dividend.pay_date or dividend.ex_date
            price, currency = self._in_currency(
                dividend, day, (holding.currency or "").upper(), rates
            )
            amount = round_money(shares.shares * price, currency)
            if amount <= 0:
                continue
            result.suggestions.append(
                DividendSuggestion(
                    ex_date=dividend.ex_date,
                    date=day,
                    pay_date_known=dividend.pay_date is not None,
                    shares=shares.shares,
                    certainty=shares.certainty,
                    per_share=dividend.amount,
                    per_share_currency=dividend.currency,
                    amount=amount,
                    price=price,
                    currency=currency,
                    discarded=dividend.ex_date in discarded,
                    withholding=expected.of(holding.entry, day),
                )
            )
        return result

    @staticmethod
    def _search_start(history: HoldingHistory, transactions: list[HoldingTx]) -> date:
        """From its first purchase, or some years before its first save when none
        says since when it was held, but never from an earlier time it was."""
        first = history.first_recorded
        start = first - relativedelta(years=UNKNOWN_HISTORY_YEARS)
        for tx in transactions:
            trade = trade_of(tx)
            if trade is not None:
                start = min(start, trade.day)
        if history.absent_since is not None:
            start = max(start, history.absent_since + timedelta(days=1))
        return start

    async def _transactions(self, holding: ManualHolding) -> _EntityTransactions:
        stored = await self._transaction_port.get_by_entity(holding.entity.id)
        entry = holding.entry
        isin = (entry.isin or "").strip().upper()
        ticker = (getattr(entry, "ticker", None) or "").strip().upper()
        name = (entry.name or "").strip().casefold()
        result = _EntityTransactions([], [], [])
        for tx in stored.investment or []:
            if (
                not isinstance(tx, HOLDING_TX_CLASSES)
                or tx.product_type != holding.product_type
            ):
                continue
            same_key = tx_asset_key(tx) == holding.asset_key
            by_hand = tx.source == DataSource.MANUAL
            if same_key and by_hand:
                result.of_holding.append(tx)
            if tx.type != TxType.DIVIDEND:
                continue
            tx_isin = (tx.isin or "").strip().upper()
            tx_ticker = (getattr(tx, "ticker", None) or "").strip().upper()
            same_ticker = bool(ticker) and tx_ticker == ticker
            same_name = bool(name) and (tx.name or "").strip().casefold() == name
            # others share its ticker or its name, but not both: then it is the
            # same one before its ISIN changed
            another = isin and tx_isin and tx_isin != isin
            if same_key or (
                same_ticker and same_name if another else same_ticker or same_name
            ):
                result.dividends.append(_with_kind(tx, entry))
            elif by_hand:
                result.other_dividends.append(tx)
        result.of_holding.sort(key=lambda tx: tx.date)
        return result

    async def _residence(self, request: FindManualDividendsRequest) -> Optional[str]:
        settings = await self._config_port.load_sections({SettingsSection.GENERAL})
        confirmed = settings.general and settings.general.taxResidenceCountry
        return confirmed or request.assumed_residence

    @staticmethod
    def _last_withheld(
        holding: ManualHolding,
        stored: _EntityTransactions,
        rules: DividendWithholdingRules,
    ) -> Optional[HoldingTx]:
        """The last of its dividends that says what was withheld, or the last
        one of an asset of the same country and kind at the same entity, unless
        either is not taxed as the rest of its country."""
        payer = _payer(holding.entry)
        neighbours = []
        if payer and rules.taxed_as_its_country(payer):
            for other in stored.other_dividends:
                tx = _with_kind(other, holding.entry)
                paid_by = _payer(tx)
                if (
                    paid_by
                    and rules.taxed_as_its_country(paid_by)
                    and (paid_by.country, paid_by.kind) == (payer.country, payer.kind)
                ):
                    neighbours.append(tx)
        for transactions in (stored.dividends, neighbours):
            if known := _last_first(transactions):
                return known[0]
        return None

    async def _provider_dividends(
        self, holding: ManualHolding, instrument: InstrumentDataRequest, since: date
    ) -> Optional[InstrumentDividends]:
        resolved = await self._price_history.get_resolved_symbol(
            InstrumentHistoryLoader.price_key(holding.product_type, holding.asset_key)
        )
        symbol, source = resolved or (None, None)
        return await self._provider.get_dividends(instrument, since, symbol, source)

    @staticmethod
    def _not_recorded(
        dividends: list[InstrumentDividend], recorded: list[HoldingTx]
    ) -> list[InstrumentDividend]:
        from_suggestions = dividends_dated(
            dividends,
            {ex_date for tx in recorded if (ex_date := ex_date_of_ref(tx.ref))},
        )
        left = [
            dividend
            for dividend in dividends
            if dividend.ex_date not in from_suggestions
        ]
        matched = recorded_dividends(
            left, [local_day(tx.date) for tx in recorded if not ex_date_of_ref(tx.ref)]
        )
        return [dividend for dividend in left if dividend.ex_date not in matched]

    async def _reported_splits(
        self, holding: ManualHolding, instrument: InstrumentDataRequest, since: date
    ) -> dict[date, Dezimal]:
        reported = await self._history_loader.splits(
            {holding.asset_key: instrument},
            {holding.asset_key: (since, today() - timedelta(days=1))},
            today(),
        )
        return reported.get(holding.asset_key, {})

    async def _rates(
        self, currency: Optional[str], dividends: list[InstrumentDividend]
    ) -> Optional[HistoricExchangeRates]:
        currencies = {dividend.currency for dividend in dividends}
        if not currency or currencies == {currency.upper()}:
            return None
        try:
            return await self._fx.get_historic_rates(currencies | {currency.upper()})
        except Exception:
            self._log.exception("Could not load historic exchange rates")
            return None

    @staticmethod
    def _in_currency(
        dividend: InstrumentDividend,
        day: date,
        currency: str,
        rates: Optional[HistoricExchangeRates],
    ) -> tuple[Dezimal, str]:
        """What each share was paid in the currency of the holding, at the
        reference rate of that day, or as it was announced when there is none."""
        if not currency or dividend.currency == currency or rates is None:
            return dividend.amount, dividend.currency
        paid_units = rates.units_per_eur(dividend.currency, day)
        units = rates.units_per_eur(currency, day)
        if not paid_units or not units:
            return dividend.amount, dividend.currency
        return round_shares(dividend.amount / paid_units * units), currency
