import logging
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Optional
from uuid import UUID, uuid4

from dateutil.tz import tzlocal

from application.ports.gains_timeline_port import GainsTimelinePort
from application.ports.historic_exchange_rate_provider import (
    HistoricExchangeRateProvider,
)
from application.ports.instrument_price_history_port import (
    InstrumentPriceHistoryPort,
)
from application.ports.networth_timeline_port import NetworthTimelinePort
from application.ports.position_port import PositionPort
from application.ports.transaction_port import TransactionPort
from application.ports.virtual_import_registry import VirtualImportRegistry
from application.use_cases.manual_historic_common import load_manual_position
from application.use_cases.manual_transaction_common import (
    ManualTransactionVirtualImportHelper,
)
from domain.dezimal import Dezimal
from domain.dividends import NewManualDividend, dividend_tx_ref
from domain.entity import Entity
from domain.exception.exceptions import ManualInvestmentNotFound
from domain.fetch_record import DataSource
from domain.gains_timeline import GainsAssetFilter
from domain.global_position import (
    CryptoCurrencyPosition,
    EquityType,
    GlobalPosition,
    ManualTransactionChanges,
    ProductType,
    StockDetail,
    UpdatePositionRequest,
)
from domain.instrument import InstrumentDataRequest, InstrumentType
from domain.manual_entry_options import ManualPurchase, ShareChangeKind
from domain.manual_holding_entries import (
    HOLDING_TX_CLASSES,
    HoldingEntry,
    HoldingTx,
    container_entries,
    entry_asset_key,
    entry_currency,
    entry_shares,
    tx_asset_key,
    tx_shares,
)
from domain.manual_holdings import (
    HOLDING_PRODUCT_TYPES,
    TRADE_TX_REF_PREFIX,
    HoldingHistory,
    HoldingRecord,
    InvalidManualTrade,
    InvalidManualTradeReason,
    check_new_holding_purchases,
    check_reconciles,
    check_trade_day,
)
from domain.manual_lots import (
    LotBook,
    LotTrade,
    SplitFactor,
    build_lot_book,
    split_factor_from,
)
from domain.money import round_money, round_shares
from domain.splits import (
    ShareCounts,
    ShareMove,
    ShareSplit,
    followed_splits,
    split_tx_ref,
    with_splits,
)
from domain.trade_matching import quantity_dust, quantity_slack
from domain.transactions import (
    HOLDING_TRADE_TX_TYPES,
    CryptoCurrencyTx,
    FundTx,
    StockTx,
    Transactions,
    TxType,
    compute_net_amount,
)


def local_day(moment: datetime) -> date:
    if moment.tzinfo is None:
        return moment.date()
    return moment.astimezone(tzlocal()).date()


def local_midnight(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=tzlocal())


def today() -> date:
    return datetime.now(tzlocal()).date()


@dataclass
class ManualHolding:
    entity: Entity
    product_type: ProductType
    position: GlobalPosition
    index: int
    entry: HoldingEntry
    asset_key: str

    @property
    def entries(self) -> list[HoldingEntry]:
        return container_entries(self.position.products[self.product_type])

    @property
    def shares(self) -> Dezimal:
        return entry_shares(self.entry)

    @property
    def cost(self) -> Optional[Dezimal]:
        return self.entry.initial_investment

    @property
    def currency(self) -> Optional[str]:
        return entry_currency(self.entry)

    @property
    def shares_elsewhere(self) -> Optional[Dezimal]:
        """Units of the same asset the entity keeps as another holding, None
        when this is the only one. Its trades tell both apart no more than its
        saves do."""
        others = [
            entry_shares(entry)
            for index, entry in enumerate(self.entries)
            if index != self.index
            and entry_asset_key(self.product_type, entry) == self.asset_key
        ]
        return sum(others, Dezimal(0)) if others else None


@dataclass
class HoldingState:
    """What is known about a hand-kept holding: its trades, lots and saves.

    The trades are in the holding's currency. ``lots_known`` is False when some
    could not be brought to it: what each unit cost cannot be told then."""

    transactions: list[HoldingTx]
    trades: list[LotTrade]
    split_factor: SplitFactor
    history: HoldingHistory
    book: LotBook
    lots_known: bool = True


def instrument_of(holding: ManualHolding) -> Optional[InstrumentDataRequest]:
    """How to look a stock, ETF or fund up. Never by its name, which others may
    share."""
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


def trade_of(tx: HoldingTx) -> Optional[LotTrade]:
    """The trade a transaction records, in the currency it was recorded in."""
    shares = tx_shares(tx)
    if tx.type not in HOLDING_TRADE_TX_TYPES or not shares or shares <= 0:
        return None
    return LotTrade(
        kind=tx.type,
        day=local_day(tx.date),
        shares=shares,
        amount=tx.amount,
        fees=tx.fees or Dezimal(0),
        tx_id=tx.id,
    )


def splits_of(transactions: list[HoldingTx]) -> dict[date, Dezimal]:
    return {
        local_day(tx.date): tx.split_ratio
        for tx in transactions
        if tx.type == TxType.SPLIT and tx.split_ratio and tx.split_ratio > 0
    }


def share_counts(history: HoldingHistory, transactions: list[HoldingTx]) -> ShareCounts:
    """What the saves of the holding and its trades tell of its splits, leaving
    out an earlier time it was held. Its last save is still what it shows today."""
    trades = [trade for tx in transactions if (trade := trade_of(tx))]
    records = list(history.records)
    if records and records[-1].day < today():
        records.append(HoldingRecord(today(), records[-1].shares))
    return ShareCounts(
        records=records,
        moves=[
            ShareMove(trade.day, trade.shares if trade.incoming else -trade.shares)
            for trade in trades
            if history.absent_since is None or trade.day > history.absent_since
        ],
    )


class ManualHoldingLedger:
    """Keeps the hand-kept stocks, funds and coins and their transactions
    coherent."""

    def __init__(
        self,
        transaction_port: TransactionPort,
        gains_timeline_port: GainsTimelinePort,
        virtual_import_registry: VirtualImportRegistry,
        position_port: PositionPort,
        instrument_price_history: Optional[InstrumentPriceHistoryPort] = None,
        networth_timeline_port: Optional[NetworthTimelinePort] = None,
        historic_exchange_rate_provider: Optional[HistoricExchangeRateProvider] = None,
    ):
        self._transaction_port = transaction_port
        self._gains_timeline_port = gains_timeline_port
        self._virtual_import_registry = virtual_import_registry
        self._position_port = position_port
        self._instrument_price_history = instrument_price_history
        self._networth_timeline_port = networth_timeline_port
        self._fx = historic_exchange_rate_provider
        self._tx_helper = ManualTransactionVirtualImportHelper(virtual_import_registry)
        self._log = logging.getLogger(__name__)

    async def find(
        self, entity_id: UUID, product_type: ProductType, entry_id: UUID
    ) -> ManualHolding:
        if product_type not in HOLDING_PRODUCT_TYPES:
            raise ValueError(f"Not a holding: {product_type.value}")
        position = await load_manual_position(
            self._virtual_import_registry, self._position_port, entity_id
        )
        container = position.products.get(product_type) if position else None
        for index, entry in enumerate(container_entries(container)):
            if entry.id == entry_id:
                return ManualHolding(
                    entity=position.entity,
                    product_type=product_type,
                    position=position,
                    index=index,
                    entry=entry,
                    asset_key=entry_asset_key(product_type, entry),
                )
        raise ManualInvestmentNotFound(entry_id)

    async def match(
        self, entity_id: UUID, product_type: ProductType, asset_key: str
    ) -> Optional[ManualHolding]:
        """The hand-kept holding of the entity a transaction of ``asset_key``
        belongs to, when exactly one holds it."""
        if product_type not in HOLDING_PRODUCT_TYPES:
            return None
        position = await load_manual_position(
            self._virtual_import_registry, self._position_port, entity_id
        )
        container = position.products.get(product_type) if position else None
        matches = [
            (index, entry)
            for index, entry in enumerate(container_entries(container))
            if entry_asset_key(product_type, entry) == asset_key
        ]
        if len(matches) != 1:
            return None
        index, entry = matches[0]
        return ManualHolding(
            entity=position.entity,
            product_type=product_type,
            position=position,
            index=index,
            entry=entry,
            asset_key=asset_key,
        )

    async def transactions(
        self, entity_id: UUID, product_type: ProductType, asset_key: str
    ) -> list[HoldingTx]:
        stored = await self._transaction_port.get_by_entity_and_source(
            entity_id, DataSource.MANUAL
        )
        return sorted(
            (
                tx
                for tx in stored.investment or []
                if isinstance(tx, HOLDING_TX_CLASSES)
                and tx.product_type == product_type
                and tx_asset_key(tx) == asset_key
            ),
            key=lambda tx: tx.date,
        )

    async def recorded_splits(
        self,
        product_type: ProductType,
        asset_key: str,
        transactions: list[HoldingTx],
    ) -> dict[date, Dezimal]:
        """The splits transactions of the asset tell, by day: the ones of the
        holding and then any other."""
        elsewhere = {
            split.day: split.ratio
            for split in await self._gains_timeline_port.get_split_ratios(
                [GainsAssetFilter(product_type=product_type, asset_keys=[asset_key])]
            )
            if split.asset_key == asset_key
        }
        return with_splits(splits_of(transactions), elsewhere)

    async def followed_splits(
        self,
        product_type: ProductType,
        asset_key: str,
        transactions: list[HoldingTx],
        history: HoldingHistory,
        reported: Optional[dict[date, Dezimal]] = None,
    ) -> dict[date, Dezimal]:
        """Splits from the same sources as the gains timeline: split
        transactions of the asset, then the ones the provider reports, cached
        unless they are given, that the holding went through."""
        recorded = await self.recorded_splits(product_type, asset_key, transactions)
        if (
            reported is None
            and product_type == ProductType.STOCK_ETF
            and self._instrument_price_history is not None
        ):
            reported = {
                split.date: split.ratio
                for split in await self._instrument_price_history.get_splits(asset_key)
            }
        return followed_splits(
            recorded, reported or {}, [share_counts(history, transactions)]
        )

    async def split_factor(
        self,
        product_type: ProductType,
        asset_key: str,
        transactions: list[HoldingTx],
        history: HoldingHistory,
    ) -> SplitFactor:
        return split_factor_from(
            await self.followed_splits(product_type, asset_key, transactions, history)
        )

    async def history(
        self, entity_id: UUID, product_type: ProductType, asset_key: str
    ) -> HoldingHistory:
        snapshots = await self._gains_timeline_port.get_asset_snapshots(
            [GainsAssetFilter(product_type=product_type, asset_keys=[asset_key])],
            [str(entity_id)],
        )
        latest: dict[date, tuple[datetime, Dezimal]] = {}
        for snapshot in snapshots:
            if snapshot.source != DataSource.MANUAL or snapshot.entity_id not in (
                None,
                str(entity_id),
            ):
                continue
            shares = sum(
                (
                    valuation.quantity or Dezimal(0)
                    for valuation in snapshot.valuations
                    if valuation.product_type == product_type
                    and valuation.asset_key == asset_key
                ),
                Dezimal(0),
            )
            day = local_day(snapshot.moment)
            known = latest.get(day)
            if known is None or known[0] <= snapshot.moment:
                latest[day] = (snapshot.moment, shares)
        return HoldingHistory.from_records(
            HoldingRecord(day, shares) for day, (_, shares) in latest.items()
        )

    async def in_currency(
        self, trade: LotTrade, currency: Optional[str], target: Optional[str]
    ) -> Optional[LotTrade]:
        """``trade`` with its money in ``target`` at the reference rate of its
        day, None when there is none. Never at today's rate."""
        source = (currency or "").upper()
        target = (target or "").upper()
        if source == target or trade.kind == TxType.REWARD:
            return trade
        if not source or not target or self._fx is None:
            return None
        try:
            rates = await self._fx.get_historic_rates({source, target})
        except Exception:
            self._log.exception("Could not load historic exchange rates")
            return None
        if rates is None:
            return None
        source_units = rates.units_per_eur(source, trade.day)
        target_units = rates.units_per_eur(target, trade.day)
        if not source_units or not target_units:
            return None
        rate = target_units / source_units
        return replace(
            trade,
            amount=round_money(trade.amount * rate, target),
            fees=round_money(trade.fees * rate, target),
        )

    async def trade_in(self, holding: ManualHolding, tx: HoldingTx) -> LotTrade:
        """The trade a transaction of the holding records, in its currency."""
        trade = trade_of(tx)
        if trade is None:
            raise InvalidManualTrade(InvalidManualTradeReason.NOT_POSITIVE)
        converted = await self.in_currency(trade, tx.currency, holding.currency)
        if converted is None:
            raise InvalidManualTrade(
                InvalidManualTradeReason.RATE_UNAVAILABLE, trade.day
            )
        return converted

    async def holding_state(self, holding: ManualHolding) -> HoldingState:
        product_type, asset_key = holding.product_type, holding.asset_key
        transactions = await self.transactions(
            holding.entity.id, product_type, asset_key
        )
        trades: list[LotTrade] = []
        lots_known = True
        for tx in transactions:
            trade = trade_of(tx)
            if trade is None:
                continue
            converted = await self.in_currency(trade, tx.currency, holding.currency)
            lots_known = lots_known and converted is not None
            trades.append(converted or trade)
        history = await self.history(holding.entity.id, product_type, asset_key)
        split_factor = await self.split_factor(
            product_type, asset_key, transactions, history
        )
        return HoldingState(
            transactions=transactions,
            trades=trades,
            split_factor=split_factor,
            history=history,
            book=build_lot_book(
                holding.shares,
                holding.cost or Dezimal(0),
                # the trades of an asset kept as several holdings do not say
                # which one they are of, so each goes by its average cost
                trades if lots_known and holding.shares_elsewhere is None else [],
                split_factor,
                quantity_dust(product_type),
            ),
            lots_known=lots_known,
        )

    @staticmethod
    def trade_tx(
        entity: Entity,
        product_type: ProductType,
        entry: HoldingEntry,
        kind: TxType,
        day: date,
        shares: Dezimal,
        price: Dezimal,
        fees: Dezimal = Dezimal(0),
        amount: Optional[Dezimal] = None,
    ) -> HoldingTx:
        """A BUY, SELL or REWARD of the holding: the amount typed as it is, or
        shares times price, in the currency's precision. A reward moves no money
        and keeps the price only to tell what it was worth."""
        currency = entry_currency(entry)
        if not currency:
            raise InvalidManualTrade(InvalidManualTradeReason.MISSING_CURRENCY)
        if kind == TxType.REWARD:
            amount = fees = Dezimal(0)
        else:
            amount = round_money(
                amount if amount is not None else shares * price, currency
            )
        common = dict(
            id=uuid4(),
            ref=f"{TRADE_TX_REF_PREFIX}{uuid4().hex}",
            name=entry.name or getattr(entry, "symbol", None) or "",
            amount=amount,
            currency=currency,
            type=kind,
            date=local_midnight(day),
            entity=entity,
            source=DataSource.MANUAL,
            product_type=product_type,
            price=price,
            fees=fees,
            retentions=Dezimal(0),
        )
        if isinstance(entry, CryptoCurrencyPosition):
            tx = CryptoCurrencyTx(
                **common,
                currency_amount=shares,
                symbol=entry.symbol,
                contract_address=entry.contract_address or None,
            )
        elif kind == TxType.REWARD:
            raise InvalidManualTrade(InvalidManualTradeReason.REWARD_NOT_ALLOWED)
        else:
            common.update(
                shares=shares, isin=entry.isin or None, market=entry.market or None
            )
            tx = (
                StockTx(**common, ticker=entry.ticker or None, equity_type=entry.type)
                if product_type == ProductType.STOCK_ETF
                else FundTx(**common, fund_type=entry.type)
            )
        tx.net_amount = compute_net_amount(tx)
        return tx

    @staticmethod
    def dividend_tx(
        entity: Entity,
        product_type: ProductType,
        entry: HoldingEntry,
        dividend: NewManualDividend,
    ) -> HoldingTx:
        amount = round_money(dividend.amount, dividend.currency)
        price = dividend.price
        if (
            price is None
            or round_money(dividend.shares * price, dividend.currency) != amount
        ):
            price = round_shares(amount / dividend.shares)
        common = dict(
            id=uuid4(),
            ref=dividend_tx_ref(dividend.ex_date, uuid4().hex),
            name=entry.name or "",
            amount=amount,
            currency=dividend.currency,
            type=TxType.DIVIDEND,
            date=local_midnight(dividend.date),
            entity=entity,
            source=DataSource.MANUAL,
            product_type=product_type,
            shares=dividend.shares,
            price=price,
            fees=Dezimal(0),
            retentions=(
                round_money(dividend.retentions, dividend.currency)
                if dividend.retentions is not None
                else None
            ),
            isin=entry.isin or None,
            market=entry.market or None,
        )
        tx = (
            StockTx(**common, ticker=entry.ticker or None, equity_type=entry.type)
            if product_type == ProductType.STOCK_ETF
            else FundTx(**common, fund_type=entry.type)
        )
        tx.net_amount = compute_net_amount(tx)
        return tx

    @staticmethod
    def split_tx(entity: Entity, entry: StockDetail, split: ShareSplit) -> StockTx:
        tx = StockTx(
            id=uuid4(),
            ref=split_tx_ref(split.day, uuid4().hex),
            name=entry.name or "",
            amount=Dezimal(0),
            currency=entry.currency,
            type=TxType.SPLIT,
            date=local_midnight(split.day),
            entity=entity,
            source=DataSource.MANUAL,
            product_type=ProductType.STOCK_ETF,
            shares=None,
            price=Dezimal(0),
            fees=Dezimal(0),
            retentions=Dezimal(0),
            isin=entry.isin or None,
            market=entry.market or None,
            ticker=entry.ticker or None,
            equity_type=entry.type,
            split_ratio=split.ratio,
        )
        tx.net_amount = compute_net_amount(tx)
        return tx

    async def save_transactions(
        self, entity_id: UUID, transactions: list[HoldingTx]
    ) -> list[UUID]:
        if not transactions:
            return []
        await self._transaction_port.save(Transactions(investment=transactions))
        await self._tx_helper.refresh(entity_id, has_transactions=True)
        return [tx.id for tx in transactions]

    async def delete_transactions(self, entity_id: UUID, tx_ids: list[UUID]):
        for tx_id in tx_ids:
            await self._transaction_port.delete_by_id(tx_id)
        if tx_ids:
            stored = await self._transaction_port.get_by_entity_and_source(
                entity_id, DataSource.MANUAL
            )
            await self._tx_helper.refresh(
                entity_id,
                has_transactions=bool(
                    (stored.account or []) + (stored.investment or [])
                ),
            )

    def purchase_tx(
        self,
        entity: Entity,
        product_type: ProductType,
        entry: HoldingEntry,
        purchase: ManualPurchase,
    ) -> HoldingTx:
        return self.trade_tx(
            entity,
            product_type,
            entry,
            TxType.REWARD if purchase.received else TxType.BUY,
            purchase.date,
            purchase.shares,
            purchase.price,
            purchase.fees,
            purchase.amount,
        )

    @staticmethod
    def market_value_after(
        entry: HoldingEntry, shares: Dezimal, price: Dezimal, day: date
    ) -> Optional[Dezimal]:
        """A trade dated today prices the whole holding; an older one keeps
        the price it had. A coin has a quote of its own, maybe in another
        currency, so a trade only prices it when it had none."""
        if shares <= 0:
            return Dezimal(0)
        held = entry_shares(entry)
        if isinstance(entry, CryptoCurrencyPosition):
            if entry.market_value is not None and held > 0:
                return entry.market_value * shares / held
            return shares * price if day == today() and price > 0 else None
        if day == today() or not held or held <= 0:
            return shares * price
        return entry.market_value * shares / held

    # -- manual position saves -------------------------------------------

    async def prepare(
        self,
        entity: Entity,
        prior_position: Optional[GlobalPosition],
        request: UpdatePositionRequest,
        creates_transactions,
    ) -> "HoldingSaveChanges":
        """Works out, before the save writes its snapshot, the trades the save
        implies (purchases of new holdings, trades behind share count changes)
        and what goes away with removed holdings. Invalid trades stop the save."""
        changes = HoldingSaveChanges()
        for product_type in HOLDING_PRODUCT_TYPES:
            if product_type not in request.products:
                continue
            entries = container_entries(request.products[product_type])
            prior_container = (
                prior_position.products.get(product_type) if prior_position else None
            )
            previous_entries = {
                entry.id: entry for entry in container_entries(prior_container)
            }
            for index, entry in enumerate(entries):
                previous = previous_entries.get(entry.id) if entry.id else None
                changes.trades.extend(
                    await self._entry_trades(
                        entity,
                        product_type,
                        entry,
                        entries,
                        previous,
                        request.options_for(product_type, index),
                        creates_transactions(entry),
                    )
                )
            kept_ids = {entry.id for entry in entries if entry.id}
            remaining_keys = {entry_asset_key(product_type, e) for e in entries}
            for entry_id, previous in previous_entries.items():
                if entry_id in kept_ids:
                    continue
                key = entry_asset_key(product_type, previous)
                if key in remaining_keys:
                    # another holding of the entity keeps the asset and its trades
                    continue
                if entry_id in request.discard_transactions_of:
                    changes.discarded.append((product_type, key))
                if entry_id in request.entries_added_by_mistake:
                    changes.mistaken.append((product_type, key))
        return changes

    async def apply(
        self, entity: Entity, changes: "HoldingSaveChanges"
    ) -> ManualTransactionChanges:
        result = ManualTransactionChanges.empty()
        discarded: list[UUID] = []
        for product_type, key in changes.discarded:
            discarded.extend(
                tx.id for tx in await self.transactions(entity.id, product_type, key)
            )
        await self.delete_transactions(entity.id, discarded)
        result.deleted.extend(discarded)
        for product_type, key in changes.mistaken:
            await self._position_port.delete_manual_holding_history(
                entity.id, product_type, key
            )
        if changes.mistaken and self._networth_timeline_port is not None:
            await self._networth_timeline_port.invalidate()
        result.created.extend(await self.save_transactions(entity.id, changes.trades))
        return result

    async def _entry_trades(
        self,
        entity: Entity,
        product_type: ProductType,
        entry: HoldingEntry,
        entries: list[HoldingEntry],
        previous: Optional[HoldingEntry],
        options,
        creates_transactions: bool,
    ) -> list[HoldingTx]:
        if options is None or not creates_transactions:
            return []
        current_day = today()
        if previous is None:
            if not options.purchases:
                return []
            history = await self.history(
                entity.id, product_type, entry_asset_key(product_type, entry)
            )
            check_new_holding_purchases(
                options.purchases,
                entry_shares(entry),
                history,
                current_day,
                quantity_dust(product_type),
            )
            return [
                self.purchase_tx(entity, product_type, entry, purchase)
                for purchase in options.purchases
            ]
        change = options.share_change
        if change is None or change.kind == ShareChangeKind.CORRECTION:
            return []
        difference = entry_shares(entry) - entry_shares(previous)
        if difference == 0:
            return []
        received = change.kind == ShareChangeKind.REWARD
        price = change.price
        if price is None and received:
            # what it was worth is only told when known
            price = Dezimal(0)
        if change.date is None or price is None or price < 0:
            raise InvalidManualTrade(InvalidManualTradeReason.NOT_POSITIVE)
        if received:
            if difference < 0:
                raise InvalidManualTrade(InvalidManualTradeReason.REWARD_NOT_ALLOWED)
            kind = TxType.REWARD
        else:
            kind = TxType.BUY if difference > 0 else TxType.SELL
        history = await self.history(
            entity.id, product_type, entry_asset_key(product_type, previous)
        )
        check_trade_day(history, kind, change.date, current_day)
        key = entry_asset_key(product_type, previous)
        keys = {key, entry_asset_key(product_type, entry)}
        transactions = await self.transactions(entity.id, product_type, key)
        check_reconciles(
            history,
            [trade for tx in transactions if (trade := trade_of(tx))]
            + [
                LotTrade(
                    kind,
                    change.date,
                    abs(difference),
                    round_money(abs(difference) * price, entry_currency(entry)),
                    change.fees,
                )
            ],
            await self.split_factor(product_type, key, transactions, history),
            current_day,
            # the saves show every holding of the asset together
            held_now=sum(
                (
                    entry_shares(other)
                    for other in entries
                    if entry_asset_key(product_type, other) in keys
                ),
                Dezimal(0),
            ),
            slack=quantity_slack(product_type),
        )
        return [
            self.trade_tx(
                entity,
                product_type,
                entry,
                kind,
                change.date,
                abs(difference),
                price,
                change.fees,
            )
        ]


@dataclass
class HoldingSaveChanges:
    trades: list[HoldingTx] = field(default_factory=list)
    # (product type, asset key) of removed holdings whose trades go too
    discarded: list[tuple[ProductType, str]] = field(default_factory=list)
    # and of those that never existed, so they leave the history as well
    mistaken: list[tuple[ProductType, str]] = field(default_factory=list)
