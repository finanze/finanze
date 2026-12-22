import logging
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

from application.ports.discarded_dividend_port import DiscardedDividendPort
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
    local_day,
    today,
    trade_of,
)
from dateutil.relativedelta import relativedelta
from domain.dezimal import Dezimal
from domain.dividends import (
    DIVIDEND_PRODUCT_TYPES,
    UNKNOWN_HISTORY_YEARS,
    DividendSearchStatus,
    DividendSuggestion,
    HeldShares,
    ManualDividends,
    ex_date_of_ref,
    recorded_dividends,
    retention_rate,
)
from domain.exception.exceptions import InstrumentProviderUnavailable
from domain.exchange_rate import HistoricExchangeRates
from domain.fetch_record import DataSource
from domain.global_position import EquityType, ProductType
from domain.instrument import InstrumentDataRequest, InstrumentType
from domain.instrument_history import (
    InstrumentDividend,
    InstrumentDividends,
    changes_share_count,
)
from domain.manual_holding_entries import HOLDING_TX_CLASSES, HoldingTx, tx_asset_key
from domain.manual_holdings import HoldingHistory, HoldingRecord, ManualHoldingRequest
from domain.manual_lots import split_factor_from
from domain.money import round_money, round_shares
from domain.trade_matching import quantity_dust, quantity_slack
from domain.transactions import TxType
from domain.use_cases.find_manual_dividends import FindManualDividends


@dataclass
class _EntityTransactions:
    # hand-entered ones of the holding
    of_holding: list[HoldingTx]
    # dividends of the asset, whatever they come from
    dividends: list[HoldingTx]
    # the other hand-entered dividends of the entity
    other_dividends: list[HoldingTx]


class FindManualDividendsImpl(FindManualDividends):
    """The dividends a hand-kept stock, ETF or fund paid while it was held and
    that nobody recorded, to be confirmed before they become transactions."""

    def __init__(
        self,
        holding_ledger: ManualHoldingLedger,
        transaction_port: TransactionPort,
        discarded_dividend_port: DiscardedDividendPort,
        instrument_history_provider: InstrumentHistoryProvider,
        instrument_price_history: InstrumentPriceHistoryPort,
        historic_exchange_rate_provider: HistoricExchangeRateProvider,
    ):
        self._ledger = holding_ledger
        self._transaction_port = transaction_port
        self._discarded = discarded_dividend_port
        self._provider = instrument_history_provider
        self._price_history = instrument_price_history
        self._history_loader = InstrumentHistoryLoader(
            instrument_history_provider, instrument_price_history
        )
        self._fx = historic_exchange_rate_provider
        self._log = logging.getLogger(__name__)

    async def execute(self, request: ManualHoldingRequest) -> ManualDividends:
        if request.product_type not in DIVIDEND_PRODUCT_TYPES:
            raise ValueError(f"It pays no dividends: {request.product_type.value}")
        holding = await self._ledger.find(
            request.entity_id, request.product_type, request.entry_id
        )
        stored = await self._transactions(holding)
        result = ManualDividends(
            status=DividendSearchStatus.DONE,
            retention_rate=self._usual_retention(holding, stored),
        )
        instrument = self._instrument(holding)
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
        held = HeldShares(
            history,
            [trade for tx in stored.of_holding if (trade := trade_of(tx))],
            await self._split_factor(holding, instrument, stored.of_holding, since),
            quantity_dust(holding.product_type),
            quantity_slack(holding.product_type),
        )
        discarded = await self._discarded.get_ex_dates(
            holding.entity.id, holding.product_type, holding.asset_key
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
                )
            )
        return result

    @staticmethod
    def _instrument(holding: ManualHolding) -> Optional[InstrumentDataRequest]:
        """How to look the asset up. Never by its name, which others may share."""
        entry = holding.entry
        isin = (entry.isin or "").strip().upper() or None
        ticker = (getattr(entry, "ticker", None) or "").strip() or None
        if isin is None and ticker is None:
            return None
        if holding.product_type == ProductType.FUND:
            instrument_type = InstrumentType.MUTUAL_FUND
        elif entry.type == EquityType.ETF:
            instrument_type = InstrumentType.ETF
        else:
            instrument_type = InstrumentType.STOCK
        return InstrumentDataRequest(type=instrument_type, isin=isin, ticker=ticker)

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
            tx_ticker = (getattr(tx, "ticker", None) or "").strip().upper()
            if (
                same_key
                or (ticker and tx_ticker == ticker)
                or (name and (tx.name or "").strip().casefold() == name)
            ):
                result.dividends.append(tx)
            elif by_hand:
                result.other_dividends.append(tx)
        result.of_holding.sort(key=lambda tx: tx.date)
        return result

    @staticmethod
    def _usual_retention(
        holding: ManualHolding, stored: _EntityTransactions
    ) -> Optional[Dezimal]:
        """What was withheld from its last dividend, or from the last one of an
        asset of the same country at the same entity."""
        country = (holding.entry.isin or "").strip().upper()[:2]
        neighbours = [
            tx
            for tx in stored.other_dividends
            if country and (tx.isin or "").strip().upper()[:2] == country
        ]
        for transactions in (stored.dividends, neighbours):
            for tx in sorted(transactions, key=lambda tx: tx.date, reverse=True):
                rate = retention_rate(tx.amount, tx.retentions, tx.currency)
                if rate is not None:
                    return rate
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
        from_suggestions = {
            ex_date for tx in recorded if (ex_date := ex_date_of_ref(tx.ref))
        }
        left = [
            dividend
            for dividend in dividends
            if dividend.ex_date not in from_suggestions
        ]
        matched = recorded_dividends(
            left, [local_day(tx.date) for tx in recorded if not ex_date_of_ref(tx.ref)]
        )
        return [dividend for dividend in left if dividend.ex_date not in matched]

    async def _split_factor(
        self,
        holding: ManualHolding,
        instrument: InstrumentDataRequest,
        transactions: list[HoldingTx],
        since: date,
    ):
        splits = await self._ledger.recorded_splits(
            holding.product_type, holding.asset_key, transactions
        )
        reported = await self._history_loader.splits(
            {holding.asset_key: instrument},
            {holding.asset_key: (since, today() - timedelta(days=1))},
            today(),
        )
        for day, ratio in reported.get(holding.asset_key, {}).items():
            if changes_share_count(ratio):
                splits.setdefault(day, ratio)
        return split_factor_from(splits)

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
