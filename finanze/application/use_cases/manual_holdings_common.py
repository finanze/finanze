from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional, Union
from uuid import UUID, uuid4

from dateutil.tz import tzlocal

from application.ports.gains_timeline_port import GainsTimelinePort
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
from domain.entity import Entity
from domain.exception.exceptions import ManualInvestmentNotFound
from domain.fetch_record import DataSource
from domain.gains_timeline import GainsAssetFilter
from domain.global_position import (
    FundDetail,
    GlobalPosition,
    ManualTransactionChanges,
    ProductType,
    StockDetail,
    UpdatePositionRequest,
)
from domain.manual_entry_options import ShareChangeKind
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
    holding_asset_key,
)
from domain.money import round_money
from domain.manual_lots import (
    LotBook,
    LotTrade,
    SplitFactor,
    build_lot_book,
    split_factor_from,
)
from domain.transactions import (
    FundTx,
    StockTx,
    Transactions,
    TxType,
    compute_net_amount,
)

HoldingEntry = Union[StockDetail, FundDetail]
HoldingTx = Union[StockTx, FundTx]


def local_day(moment: datetime) -> date:
    if moment.tzinfo is None:
        return moment.date()
    return moment.astimezone(tzlocal()).date()


def local_midnight(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=tzlocal())


def today() -> date:
    return datetime.now(tzlocal()).date()


def entry_asset_key(product_type: ProductType, entry: HoldingEntry) -> str:
    return holding_asset_key(
        product_type, entry.isin, getattr(entry, "ticker", None), entry.name
    )


def tx_asset_key(tx: HoldingTx) -> str:
    return holding_asset_key(
        tx.product_type, tx.isin, getattr(tx, "ticker", None), tx.name
    )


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
        return self.position.products[self.product_type].entries


@dataclass
class HoldingState:
    """What is known about a hand-kept holding: its trades, lots and saves."""

    transactions: list[HoldingTx]
    trades: list[LotTrade]
    split_factor: SplitFactor
    history: HoldingHistory
    book: LotBook


def trade_of(tx: HoldingTx) -> Optional[LotTrade]:
    if tx.type not in (TxType.BUY, TxType.SELL) or not tx.shares:
        return None
    return LotTrade(
        kind=tx.type,
        day=local_day(tx.date),
        shares=tx.shares,
        amount=tx.amount,
        fees=tx.fees or Dezimal(0),
        tx_id=tx.id,
    )


class ManualHoldingLedger:
    """Keeps the hand-kept stocks and funds and their transactions coherent."""

    def __init__(
        self,
        transaction_port: TransactionPort,
        gains_timeline_port: GainsTimelinePort,
        virtual_import_registry: VirtualImportRegistry,
        position_port: PositionPort,
        instrument_price_history: Optional[InstrumentPriceHistoryPort] = None,
        networth_timeline_port: Optional[NetworthTimelinePort] = None,
    ):
        self._transaction_port = transaction_port
        self._gains_timeline_port = gains_timeline_port
        self._virtual_import_registry = virtual_import_registry
        self._position_port = position_port
        self._instrument_price_history = instrument_price_history
        self._networth_timeline_port = networth_timeline_port
        self._tx_helper = ManualTransactionVirtualImportHelper(virtual_import_registry)

    async def find(
        self, entity_id: UUID, product_type: ProductType, entry_id: UUID
    ) -> ManualHolding:
        if product_type not in HOLDING_PRODUCT_TYPES:
            raise ValueError(f"Not a holding: {product_type.value}")
        position = await load_manual_position(
            self._virtual_import_registry, self._position_port, entity_id
        )
        container = position.products.get(product_type) if position else None
        for index, entry in enumerate(getattr(container, "entries", None) or []):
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
            for index, entry in enumerate(getattr(container, "entries", None) or [])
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
                if isinstance(tx, (StockTx, FundTx))
                and tx.product_type == product_type
                and tx_asset_key(tx) == asset_key
            ),
            key=lambda tx: tx.date,
        )

    async def split_factor(
        self,
        product_type: ProductType,
        asset_key: str,
        transactions: list[HoldingTx],
    ) -> SplitFactor:
        """Splits from the same sources as the gains timeline: split
        transactions of the asset, then the ones cached from the provider."""
        splits: dict[date, Dezimal] = {}
        for split in await self._gains_timeline_port.get_split_ratios(
            [GainsAssetFilter(product_type=product_type, asset_keys=[asset_key])]
        ):
            if split.asset_key == asset_key and split.ratio > 0:
                splits[split.day] = split.ratio
        for tx in transactions:
            if tx.type == TxType.SPLIT and tx.split_ratio and tx.split_ratio > 0:
                splits[local_day(tx.date)] = tx.split_ratio
        if (
            product_type == ProductType.STOCK_ETF
            and self._instrument_price_history is not None
        ):
            for split in await self._instrument_price_history.get_splits(asset_key):
                if split.ratio > 0:
                    splits.setdefault(split.date, split.ratio)
        return split_factor_from(splits)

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

    async def state(
        self,
        entity_id: UUID,
        product_type: ProductType,
        asset_key: str,
        shares: Dezimal,
        cost: Dezimal,
    ) -> HoldingState:
        transactions = await self.transactions(entity_id, product_type, asset_key)
        trades = [trade for tx in transactions if (trade := trade_of(tx))]
        split_factor = await self.split_factor(product_type, asset_key, transactions)
        history = await self.history(entity_id, product_type, asset_key)
        return HoldingState(
            transactions=transactions,
            trades=trades,
            split_factor=split_factor,
            history=history,
            book=build_lot_book(shares, cost, trades, split_factor),
        )

    async def holding_state(self, holding: ManualHolding) -> HoldingState:
        return await self.state(
            holding.entity.id,
            holding.product_type,
            holding.asset_key,
            holding.entry.shares,
            holding.entry.initial_investment or Dezimal(0),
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
        """A BUY or SELL of the holding: the amount typed as it is, or shares
        times price, in the currency's precision."""
        amount = round_money(
            amount if amount is not None else shares * price, entry.currency
        )
        common = dict(
            id=uuid4(),
            ref=f"{TRADE_TX_REF_PREFIX}{uuid4().hex}",
            name=entry.name,
            amount=amount,
            currency=entry.currency,
            type=kind,
            date=local_midnight(day),
            entity=entity,
            source=DataSource.MANUAL,
            product_type=product_type,
            shares=shares,
            price=price,
            fees=fees,
            retentions=Dezimal(0),
            isin=entry.isin or None,
            market=entry.market or None,
        )
        if product_type == ProductType.STOCK_ETF:
            tx = StockTx(**common, ticker=entry.ticker or None, equity_type=entry.type)
        else:
            tx = FundTx(**common, fund_type=entry.type)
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

    @staticmethod
    def market_value_after(
        entry: HoldingEntry, shares: Dezimal, price: Dezimal, day: date
    ) -> Dezimal:
        """A trade dated today prices the whole holding; an older one keeps
        the price it had."""
        if shares <= 0:
            return Dezimal(0)
        if day == today() or not entry.shares or entry.shares <= 0:
            return shares * price
        return entry.market_value * shares / entry.shares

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
            entries = list(
                getattr(request.products[product_type], "entries", None) or []
            )
            prior_container = (
                prior_position.products.get(product_type) if prior_position else None
            )
            previous_entries = {
                entry.id: entry
                for entry in getattr(prior_container, "entries", None) or []
            }
            for index, entry in enumerate(entries):
                previous = previous_entries.get(entry.id) if entry.id else None
                changes.trades.extend(
                    await self._entry_trades(
                        entity,
                        product_type,
                        entry,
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
                options.purchases, entry.shares, history, current_day
            )
            return [
                self.trade_tx(
                    entity,
                    product_type,
                    entry,
                    TxType.BUY,
                    purchase.date,
                    purchase.shares,
                    purchase.price,
                    purchase.fees,
                    purchase.amount,
                )
                for purchase in options.purchases
            ]
        change = options.share_change
        if change is None or change.kind != ShareChangeKind.TRADE:
            return []
        difference = entry.shares - previous.shares
        if difference == 0:
            return []
        if change.date is None or change.price is None or change.price < 0:
            raise InvalidManualTrade(InvalidManualTradeReason.NOT_POSITIVE)
        kind = TxType.BUY if difference > 0 else TxType.SELL
        history = await self.history(
            entity.id, product_type, entry_asset_key(product_type, previous)
        )
        check_trade_day(history, kind, change.date, current_day)
        key = entry_asset_key(product_type, previous)
        transactions = await self.transactions(entity.id, product_type, key)
        check_reconciles(
            history,
            [trade for tx in transactions if (trade := trade_of(tx))]
            + [
                LotTrade(
                    kind,
                    change.date,
                    abs(difference),
                    round_money(abs(difference) * change.price, entry.currency),
                    change.fees,
                )
            ],
            await self.split_factor(product_type, key, transactions),
            current_day,
            held_now=entry.shares,
        )
        return [
            self.trade_tx(
                entity,
                product_type,
                entry,
                kind,
                change.date,
                abs(difference),
                change.price,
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
