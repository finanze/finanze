import asyncio
import hashlib
from copy import copy
import logging
import math
import time
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from datetime import time as dt_time
from typing import Optional
from uuid import UUID

from application.ports.entity_port import EntityPort
from application.ports.exchange_rate_storage import ExchangeRateStorage
from application.ports.gains_timeline_port import GainsTimelinePort
from application.ports.historic_exchange_rate_provider import (
    HistoricExchangeRateProvider,
)
from application.ports.instrument_history_provider import InstrumentHistoryProvider
from application.ports.metal_price_history_provider import MetalPriceHistoryProvider
from application.ports.instrument_price_history_port import InstrumentPriceHistoryPort
from application.use_cases.instrument_history_common import (
    SPLIT_ADJUSTED_SOURCES,
    InstrumentHistoryLoader,
    days_between,
)
from dateutil.tz import tzlocal
from domain.commodity import (
    COMMODITY_HISTORIC_CUTOFF,
    CommodityType,
    WeightUnit,
    to_troy_ounces,
)
from domain.constants import USD_STABLECOINS
from domain.dezimal import Dezimal, sum_of
from domain.exchange_rate import (
    FX_HISTORY_BASE,
    METAL_PRICE_CURRENCIES,
    CurrencyConverter,
    HistoricExchangeRates,
    HistoricMetalRates,
)
from domain.fetch_record import DataSource
from domain.gains_timeline import (
    AssetSnapshot,
    AssetValuation,
    FixedIncomeAccrual,
    GainsAssetFilter,
    GainsBasis,
    GainsBasisStatus,
    GainsCalculationMode,
    GainsFlow,
    GainsFlowProvenance,
    GainsSplit,
    GainsMethod,
    GainsMetrics,
    GainsNotApplicableReason,
    GainsQuality,
    GainsSettlement,
    GainsTimeline,
    GainsTimelinePoint,
    GainsTimelineQuery,
    GainsWarning,
)
from domain.global_position import EquityType, ProductType
from domain.instrument import InstrumentDataRequest, InstrumentType
from domain.instrument_history import InstrumentPricePoint
from domain.manual_holdings import HoldingRecord
from domain.manual_lots import split_factor_from
from domain.splits import (
    REPORT_DAYS,
    ShareCounts,
    ShareMove,
    followed_splits,
    recorded_split,
)
from domain.trade_matching import (
    QUANTITY_MATCH_TOLERANCE,
    SHARE_SLACK,
    PendingLeg,
    dated_legs,
    match_legs,
    quantity_dust,
    quantity_slack,
    quantity_tolerance,
)
from domain.transactions import (
    HOLDING_INFLOW_TX_TYPES,
    HOLDING_TRADE_TX_TYPES,
    TxType,
)
from domain.use_cases.get_gains_timeline import GetGainsTimeline

_FIXED_INCOME_TYPES = {
    ProductType.DEPOSIT,
    ProductType.FACTORING,
    ProductType.REAL_ESTATE_CF,
    ProductType.ALTERNATIVE,
}
# legs that give principal back
_PRINCIPAL_RETURN_TYPES = {TxType.REPAYMENT, TxType.SELL}
_INFLOW_TYPES = {
    TxType.BUY,
    TxType.RIGHT_ISSUE,
    TxType.SUBSCRIPTION,
    TxType.TRANSFER_IN,
    TxType.SWITCH_TO,
    TxType.SWAP_TO,
    TxType.INVESTMENT,
    TxType.REWARD,
}
_OUTFLOW_TYPES = {
    TxType.SELL,
    TxType.RIGHT_SELL,
    TxType.TRANSFER_OUT,
    TxType.SWITCH_FROM,
    TxType.SWAP_FROM,
    TxType.REPAYMENT,
    TxType.INTEREST,
    TxType.DIVIDEND,
}
_POSITION_CHANGING_TYPES = _INFLOW_TYPES | {
    TxType.SELL,
    TxType.RIGHT_SELL,
    TxType.TRANSFER_OUT,
    TxType.SWITCH_FROM,
    TxType.SWAP_FROM,
}
_REPLAY_PRODUCT_TYPES = {
    ProductType.STOCK_ETF,
    ProductType.FUND,
    ProductType.CRYPTO,
}
_TRANSFER_OUT_TYPES = {
    TxType.TRANSFER_OUT,
    TxType.SWITCH_FROM,
    TxType.SWAP_FROM,
}
_TRANSFER_IN_TYPES = {
    TxType.TRANSFER_IN,
    TxType.SWITCH_TO,
    TxType.SWAP_TO,
}
# Holdings recorded from these sources open their return at market value when
# no trades explain them, and their fixed income is carried back to the day it
# was invested. Reported holdings still open at their cost basis.
_RECONSTRUCTED_HOLDING_SOURCES = frozenset({DataSource.MANUAL, DataSource.SHEETS})
# Always typed in by the user, whatever source their position is stored with.
_HAND_ENTERED_PRODUCT_TYPES = frozenset({ProductType.COMMODITY})
# a stock moving custodian, as opposed to a fund switching into another fund
_CUSTODY_TRANSFER_TYPES = {
    TxType.TRANSFER_IN,
    TxType.TRANSFER_OUT,
}
_AssetIdentity = tuple[str, ProductType, str, str, str, str, str]
_InstrumentKey = tuple[ProductType, str]


class _DailyPrices(dict[date, Dezimal]):
    """Prices by day. A day without one takes the last before it."""

    def __init__(self, prices):
        super().__init__(prices)
        self._days = sorted(self)

    def at(self, day: date) -> Optional[Dezimal]:
        price = self.get(day)
        if price is not None:
            return price
        index = bisect_left(self._days, day)
        return self[self._days[index - 1]] if index else None


class _Ledger(defaultdict[_AssetIdentity, Dezimal]):
    """Amounts by holding, added up by type again only after one changes."""

    def __init__(self):
        super().__init__()
        self._by_type: Optional[dict[ProductType, Dezimal]] = None

    def __missing__(self, identity: _AssetIdentity) -> Dezimal:
        # defaultdict would add it without going through __setitem__
        self[identity] = amount = Dezimal(0)
        return amount

    def __setitem__(self, identity: _AssetIdentity, amount: Dezimal) -> None:
        self._by_type = None
        super().__setitem__(identity, amount)

    def by_type(self) -> dict[ProductType, Dezimal]:
        if self._by_type is None:
            self._by_type = GetGainsTimelineImpl._sum_by_type(self)
        return self._by_type


_PriceHistory = dict[_InstrumentKey, _DailyPrices]
_HistoricRates = dict[CommodityType, Optional[HistoricMetalRates]]
# after the metal in a metal group's asset key, which no name can hold
_METAL_GROUP_SEPARATOR = "\u001f"


@dataclass
class _StillDay:
    """The last day worked out. The ones after it are the same for as long as
    nothing happens and no price or exchange rate of what is held changes."""

    point: GainsTimelinePoint
    prices: list[_DailyPrices]
    currencies: list[str]
    historic: Optional[HistoricExchangeRates]
    quotes: tuple = ()
    repeated: bool = False

    def moved_to(self, point: GainsTimelinePoint) -> "_StillDay":
        return replace(
            self, point=point, quotes=self._quotes_at(point.date), repeated=False
        )

    def is_same_on(self, day: date) -> bool:
        return self._quotes_at(day) == self.quotes

    def repeat_on(self, day: date) -> GainsTimelinePoint:
        if not self.repeated:
            self.point = replace(
                self.point,
                metrics=self._without_return(self.point.metrics),
                breakdown={
                    product_type: self._without_return(metrics)
                    for product_type, metrics in self.point.breakdown.items()
                },
            )
            self.repeated = True
        return replace(self.point, date=day)

    @staticmethod
    def _without_return(metrics: GainsMetrics) -> GainsMetrics:
        return replace(metrics, period_return=Dezimal(0))

    def _quotes_at(self, day: date) -> tuple:
        return tuple(prices.at(day) for prices in self.prices) + tuple(
            self.historic.units_per_eur(currency, day) for currency in self.currencies
        )


@dataclass(frozen=True)
class _CacheEntry:
    data_version: str
    expires_at: float
    timeline: GainsTimeline
    fx_currencies: frozenset[str]
    fx_version: str
    # metals whose prices could not be loaded, worth asking for again
    missing_metals: frozenset[CommodityType] = frozenset()


# Share of the value whose latest snapshot must be on or after observed_until.
_OBSERVED_COVERAGE = Dezimal("0.9")

# Before this long ahead of anything recorded, carried-back pieces are kept
# weekly instead of daily.
_DAILY_CARRY_BACK = timedelta(days=730)
_SPARSE_CARRY_BACK_STEP = 7

# How many times above or below what a holding is worth at the saves around a
# trade its price can be. Beyond it, the price is in another unit or a mistake.
_TRADE_PRICE_SPREAD = Dezimal(2)

# How long an unreconciled inflow is still considered money in flight.
_INFLOW_SETTLE_DAYS = 7
# slow legs can still land this long after the trade
_LATE_SETTLE_DAYS = 14
# how far apart the two legs of a transfer can be. A switch is done in one go, so
# with more days its money would be mistaken for that of another one
_TRANSFER_DAYS = 7
_SWITCH_DAYS = 1
# brokers round traded quantities more coarsely than held ones


@dataclass
class _TransferTransition:
    source: _AssetIdentity
    target: _AssetIdentity
    target_required_quantity: Dezimal
    resolved: bool = False


@dataclass(frozen=True)
class _FixedIncomeBackfill:
    """A hand-entered fixed-income holding first snapshotted after the money
    went in: it is carried back from its investment with the terms it was
    later recorded with, its principal following the legs booked meanwhile."""

    start: date
    end: date
    valuation: AssetValuation
    principal_changes: tuple[tuple[date, Dezimal], ...]

    def valuation_at(self, day: date) -> Optional[AssetValuation]:
        if not self.start <= day <= self.end:
            return None
        # the cost, as a stake may have been valued since
        principal = (self.valuation.cost_basis or self.valuation.market_value) - sum(
            (
                change
                for change_day, change in self.principal_changes
                if change_day > day
            ),
            Dezimal(0),
        )
        if principal <= 0:
            return None
        return replace(self.valuation, market_value=principal, cost_basis=principal)


# A metal holding moving by less than this many troy ounces (about 3 mg) is
# the same weight saved again: never a purchase nor a sale.
_METAL_WEIGHT_TOLERANCE = Dezimal("0.0001")
# Hand-entered pieces are held as one holding per metal and currency: what the
# saves show, and what is carried back from purchases saved later.
_HELD_METAL = "held"
_CARRIED_METAL = "carried"


@dataclass(frozen=True)
class _LotTerms:
    """A piece as last saved, which is what its carry-back reads."""

    weight: Dezimal
    cost: Optional[Dezimal]
    purchase_date: Optional[date]
    # the first day with a metal price from the purchase on, if any
    start: Optional[date] = None
    # first saved in another metal or currency: never carried back again
    continued: bool = False


@dataclass(frozen=True)
class _CarriedLot:
    lineage: str
    purchase_date: date
    start: date
    # the save that holds it from then on
    slot: date
    weight: Dezimal
    cost: Optional[Dezimal]


@dataclass(frozen=True)
class _LotSchedule:
    carried: tuple[_CarriedLot, ...]
    # save day -> weight carried back from it
    carried_into: dict[date, Dezimal]
    # save day -> the pieces explaining what it adds beyond the weight carried
    # back, as (weight, cost per troy ounce or None when only its worth is
    # known); the weights share out whatever the save adds
    purchases: dict[date, tuple[tuple[Dezimal, Optional[Dezimal]], ...]]


def schedule_commodity_lots(
    saves: list[tuple[date, dict[str, tuple[Dezimal, Optional[Dezimal]]]]],
    terms: dict[str, _LotTerms],
    carriable: set[date],
) -> _LotSchedule:
    """Which purchases each save of one metal and currency is carried back to.

    ``saves`` holds, in order, each save's weight (troy ounces) and cost per
    piece;
    ``terms`` each piece as last saved; ``carriable`` the saves a carried
    value can be anchored to. Every net increase of the total weight is a slot
    of that weight: weight is only ever carried back from a slot and never
    beyond it, so the history holds no weight that was not entered. A dated
    piece first seen in a save fills that save's slot first, back to its first
    priced day, up to the smaller of its first and last saved weight; what
    finds no room there may fill what is still unexplained in earlier slots
    saved after its purchase, earliest purchase first. What stays unexplained
    appears on its save day, bought by the pieces explaining it. Every ounce
    of a dated piece costs the same, its last saved cost over its last saved
    weight, whenever it was carried back or added; an undated piece costs
    what it did as saved then, a new one its cost and a grown one what its
    cost grew by; either costs its worth when that is unknown."""
    tolerance = _METAL_WEIGHT_TOLERANCE
    room: dict[date, Dezimal] = {}
    # save day -> piece -> (weight it adds, cost per troy ounce of it)
    increases: dict[date, dict[str, tuple[Dezimal, Optional[Dezimal]]]] = {}
    first_seen: dict[str, tuple[date, Dezimal]] = {}

    def per_ounce_of(lineage: str) -> Optional[Dezimal]:
        lot = terms[lineage]
        if lot.cost is None or lot.weight <= 0:
            return None
        return lot.cost / lot.weight

    previous: dict[str, tuple[Dezimal, Optional[Dezimal]]] = {}
    previous_total = Dezimal(0)
    for day, pieces in saves:
        total = sum((weight for weight, _ in pieces.values()), Dezimal(0))
        for lineage, (weight, _) in pieces.items():
            first_seen.setdefault(lineage, (day, weight))
        if total > previous_total:
            room[day] = total - previous_total
            added: dict[str, tuple[Dezimal, Optional[Dezimal]]] = {}
            for lineage, (weight, cost) in pieces.items():
                before, before_cost = previous.get(lineage, (Dezimal(0), None))
                if weight <= before:
                    continue
                lot = terms.get(lineage)
                if lot is not None and lot.continued and lineage not in previous:
                    # its cost was saved in another metal or currency
                    per_ounce = None
                elif lot is not None and lot.purchase_date is not None:
                    per_ounce = per_ounce_of(lineage)
                elif lineage not in previous:
                    per_ounce = (
                        cost / weight if cost is not None and weight > 0 else None
                    )
                else:
                    per_ounce = (
                        (cost - before_cost) / (weight - before)
                        if cost is not None
                        and before_cost is not None
                        and cost > before_cost
                        else None
                    )
                added[lineage] = (weight - before, per_ounce)
            increases[day] = added
        previous, previous_total = pieces, total

    capacity: dict[str, Dezimal] = {}
    for lineage, (own, weight) in first_seen.items():
        lot = terms.get(lineage)
        if (
            lot is not None
            and not lot.continued
            and lot.purchase_date is not None
            and lot.start is not None
        ):
            capacity[lineage] = min(weight, lot.weight)
    by_purchase = sorted(
        capacity, key=lambda lineage: (terms[lineage].purchase_date, lineage)
    )
    carried: list[_CarriedLot] = []
    used: dict[str, Dezimal] = defaultdict(lambda: Dezimal(0))

    def place(lineage: str, slot: date) -> None:
        lot = terms[lineage]
        if slot not in room or slot not in carriable or lot.start >= slot:
            return
        amount = min(capacity[lineage] - used[lineage], room[slot])
        if amount <= tolerance:
            return
        used[lineage] += amount
        room[slot] -= amount
        per_ounce = per_ounce_of(lineage)
        cost = per_ounce * amount if per_ounce is not None else None
        carried.append(
            _CarriedLot(
                lineage=lineage,
                purchase_date=lot.purchase_date,
                start=lot.start,
                slot=slot,
                weight=amount,
                cost=cost,
            )
        )

    for lineage in by_purchase:
        place(lineage, first_seen[lineage][0])
    slots = sorted(room)
    for lineage in by_purchase:
        own = first_seen[lineage][0]
        for slot in slots:
            if slot >= own:
                break
            place(lineage, slot)

    carried_into: dict[date, Dezimal] = defaultdict(lambda: Dezimal(0))
    for lot in carried:
        carried_into[lot.slot] += lot.weight
    purchases: dict[date, tuple[tuple[Dezimal, Optional[Dezimal]], ...]] = {}
    for slot in slots:
        remaining = room[slot]
        if remaining <= tolerance:
            continue
        explainers: list[tuple[Dezimal, Optional[Dezimal]]] = []
        for lineage, (increase, per_ounce) in increases[slot].items():
            if first_seen[lineage][0] == slot:
                increase -= used.get(lineage, Dezimal(0))
            if increase > tolerance:
                explainers.append((increase, per_ounce))
        rest = remaining - sum((weight for weight, _ in explainers), Dezimal(0))
        if rest > tolerance:
            explainers.append((rest, None))
        purchases[slot] = tuple(explainers)
    return _LotSchedule(
        carried=tuple(carried),
        carried_into=dict(carried_into),
        purchases=purchases,
    )


@dataclass
class _MetalGroup:
    """One metal and currency of a holder, read from its saves."""

    commodity_type: CommodityType
    currency: str
    carried_identity: _AssetIdentity
    # each save day's weight and cost per piece, the day's last save only
    saves: list[tuple[date, dict[str, tuple[Dezimal, Optional[Dezimal]]]]] = field(
        default_factory=list
    )
    # each piece as last saved
    terms: dict[str, _LotTerms] = field(default_factory=dict)
    # the grouped holding each save shows
    held: dict[date, AssetValuation] = field(default_factory=dict)


@dataclass(frozen=True)
class _MetalCarry:
    """A metal group's carried-back purchases and what its saves add."""

    identity: _AssetIdentity
    currency: str
    lots: tuple[_CarriedLot, ...]
    # save day -> (metal price, value of a troy ounce) it is anchored to
    anchors: dict[date, tuple[Dezimal, Dezimal]]
    price_currency: str
    metal_rates: Optional[HistoricMetalRates]
    carried_into: dict[date, Dezimal]
    purchases: dict[date, tuple[tuple[Dezimal, Optional[Dezimal]], ...]]
    template: AssetValuation

    def lot_value(
        self,
        lot: _CarriedLot,
        day: date,
        rates: CurrencyConverter,
        through_slot: bool = False,
    ) -> Optional[Dezimal]:
        """The lot on ``day`` in the group's currency; ``through_slot`` also
        covers its save day, valued as saved, which a range opening that day
        starts with."""
        end = lot.slot if through_slot else lot.slot - timedelta(days=1)
        if not lot.start <= day <= end or self.metal_rates is None:
            return None
        anchor_price, anchor_value = self.anchors[lot.slot]
        if day == lot.slot:
            unit_value = anchor_value
        else:
            price = self.metal_rates.price_at(day, self.price_currency)
            if price is None:
                return None
            unit_value = anchor_value * price / anchor_price
        return rates.convert(
            lot.weight * unit_value, self.price_currency, self.currency, day
        )


@dataclass
class _ReplayPosition:
    quantity: Optional[Dezimal] = Dezimal(0)
    book_value: Dezimal = Dezimal(0)
    # gain that came with money moved from another fund
    carried_gain: Dezimal = Dezimal(0)
    # proceeds already redeemed but not yet subscribed on the other side, as
    # (settlement day, book value, redeemed value)
    in_flight: list[tuple[date, Dezimal, Dezimal]] = field(default_factory=list)
    # what it was last valued with and the valuation it gave
    valued: tuple = (None, None, None, None, None)
    # whether units held had no price that day
    unpriced: bool = False

    def in_flight_at(self, day: date) -> tuple[Dezimal, Dezimal]:
        book, value = Dezimal(0), Dezimal(0)
        for settles_on, leg_book, leg_value in self.in_flight:
            if day < settles_on:
                book += leg_book
                value += leg_value
        return book, value


@dataclass
class _DatedHoldings:
    """Holdings traded between two saves, as each trade left them: their units
    add up from one save to the next, so nothing has to wait for the later one.
    None is a holding sold in full."""

    by_day: dict[date, dict[_AssetIdentity, Optional[AssetValuation]]] = field(
        default_factory=lambda: defaultdict(dict)
    )
    flow_ids: set[int] = field(default_factory=set)


class GetGainsTimelineImpl(GetGainsTimeline):
    # Entries are also validated against the data version, so they only go stale
    # against market prices refreshed for the same day.
    CACHE_TTL_SECONDS = 3600

    def __init__(
        self,
        gains_timeline_port: GainsTimelinePort,
        exchange_rate_storage: ExchangeRateStorage,
        entity_port: EntityPort,
        metal_price_history_provider: MetalPriceHistoryProvider,
        instrument_history_provider: Optional[InstrumentHistoryProvider] = None,
        instrument_price_history: Optional[InstrumentPriceHistoryPort] = None,
        historic_exchange_rate_provider: Optional[HistoricExchangeRateProvider] = None,
    ):
        self._port = gains_timeline_port
        self._historic_fx_provider = historic_exchange_rate_provider
        self._exchange_rate_storage = exchange_rate_storage
        self._entity_port = entity_port
        self._metal_price_provider = metal_price_history_provider
        self._instrument_history_provider = instrument_history_provider
        self._instrument_price_history = instrument_price_history
        self._history = InstrumentHistoryLoader(
            instrument_history_provider, instrument_price_history
        )
        self._lock = asyncio.Lock()
        self._cache: dict[str, _CacheEntry] = {}
        self._splits_by_key: dict[_InstrumentKey, dict[date, Dezimal]] = {}
        # what providers list as splits and changed no share count: they only
        # divided the prices before them
        self._price_splits_by_key: dict[_InstrumentKey, dict[date, Dezimal]] = {}
        # holders kept by hand in the calculation under way
        self._reconstructed_holders: frozenset[str] = frozenset()
        # hand-entered metal groups read by the calculation under way
        self._metal_groups: dict[_AssetIdentity, _MetalGroup] = {}
        self._log = logging.getLogger(__name__)

    async def execute(self, query: GainsTimelineQuery) -> GainsTimeline:
        entity_ids, disconnected_ids = await self._resolve_entity_ids(query)
        if not entity_ids:
            return self._empty(query)

        rates = await self._exchange_rate_storage.get()
        data_version = await self._port.get_data_version()
        now = time.monotonic()
        yesterday = datetime.now(tzlocal()).date() - timedelta(days=1)
        cache_key = self._cache_key(
            query, entity_ids, disconnected_ids, rates, yesterday
        )

        async with self._lock:
            cached = self._cache.get(cache_key)
            if (
                cached is not None
                and cached.data_version == data_version
                and cached.expires_at > now
                and await self._historic_fx_version(cached.fx_currencies)
                == cached.fx_version
                and not await self._metal_prices_returned(cached.missing_metals)
            ):
                return self._slice(cached.timeline, query)

            if query.calculation_mode == GainsCalculationMode.SNAPSHOTS:
                snapshots = await self._port.get_asset_snapshots(
                    query.assets, entity_ids, disconnected_ids=disconnected_ids
                )
                self._group_commodities(snapshots, query)
                historic = await self._resolve_historic_rates(
                    snapshots, query, yesterday
                )
                converter, fx_currencies = await self._currency_converter(
                    query, rates, snapshots, [], []
                )
                timeline = self._calculate_snapshots(
                    query, snapshots, converter, historic, yesterday
                )
            else:
                snapshot_from = query.from_date
                if snapshot_from is not None:
                    snapshot_from -= timedelta(
                        days=min(_INFLOW_SETTLE_DAYS, (snapshot_from - date.min).days)
                    )
                snapshots, flows, settlements, split_ratios = await asyncio.gather(
                    self._port.get_asset_snapshots(
                        query.assets,
                        entity_ids,
                        from_date=snapshot_from,
                        disconnected_ids=disconnected_ids,
                    ),
                    self._port.get_flows(
                        query.assets, entity_ids, disconnected_ids=disconnected_ids
                    ),
                    self._port.get_settlements(
                        query.assets, entity_ids, disconnected_ids=disconnected_ids
                    ),
                    self._port.get_split_ratios(query.assets),
                )
                if not isinstance(split_ratios, list):
                    split_ratios = []
                self._group_commodities(snapshots, query)
                if snapshot_from is not None and self._has_dated_commodity(snapshots):
                    # which purchase fills which save depends on every save,
                    # also on those a bounded range leaves out
                    self._group_commodities(
                        await self._port.get_asset_snapshots(
                            query.assets, entity_ids, disconnected_ids=disconnected_ids
                        ),
                        query,
                    )
                valued_in = self._route_to_holdings(snapshots, flows, settlements)
                snapshots.extend(
                    self._alternatives_never_saved(snapshots, flows, settlements)
                )
                snapshots.extend(self._end_alternatives(snapshots, flows))
                self._find_told_in_saves(snapshots, flows)
                historic = await self._resolve_historic_rates(
                    snapshots, query, yesterday
                )
                converter, fx_currencies = await self._currency_converter(
                    query, rates, snapshots, flows, settlements
                )
                self._restate_flows(
                    [
                        flow
                        for flow in flows
                        if id(flow) in valued_in
                        and flow.moment.date()
                        <= min(query.to_date or yesterday, yesterday)
                        and self._matches(
                            flow.product_type, flow.asset_key, query.assets
                        )
                    ],
                    valued_in,
                    converter,
                )
                self._inherit_transfer_portfolios(flows)
                self._apply_asset_continuations(flows)
                history, split_requests = await self._load_holding_splits(
                    query, snapshots, flows, yesterday, split_ratios
                )
                dated_holdings = self._date_trades_between_saves(
                    query, snapshots, flows, converter
                )
                history_by_key = await self._load_replay_history(
                    query,
                    snapshots,
                    flows,
                    yesterday,
                    query.from_date,
                    history,
                    split_requests,
                    dated_holdings,
                )
                unvalued_in_ids, unvalued_out_ids = self._value_unmatched_transfers(
                    flows, history_by_key
                )
                timeline = self._calculate(
                    query,
                    snapshots,
                    flows,
                    settlements,
                    converter,
                    historic,
                    yesterday,
                    history_by_key,
                    unvalued_in_ids,
                    unvalued_out_ids,
                    dated_holdings,
                )
            timeline.observed_until = self._observed_until(
                snapshots, query, converter, min(query.to_date or yesterday, yesterday)
            )
            if (
                converter.current_rate_fallbacks
                and GainsWarning.FX_AT_CURRENT_RATES not in timeline.warnings
            ):
                timeline.warnings.append(GainsWarning.FX_AT_CURRENT_RATES)
            # only metals some snapshot or dated piece needs are looked up, so
            # any of them missing is worth asking for again
            missing_metals = frozenset(
                commodity_type
                for commodity_type, metal_rates in historic.items()
                if metal_rates is None
            )
            # a dated piece that needs prices but has none already warns; here
            # the snapshots before the cutoff that kept their stored values
            if GainsWarning.METAL_HISTORY_UNAVAILABLE not in timeline.warnings and any(
                self._revalued_before_cutoff(snapshots, commodity_type, query)
                for commodity_type in missing_metals
            ):
                # snapshots before the cutoff kept their stored values
                timeline.warnings.append(GainsWarning.METAL_HISTORY_UNAVAILABLE)
                if timeline.quality == GainsQuality.COMPLETE:
                    timeline.quality = GainsQuality.ESTIMATED
            self._cache[cache_key] = _CacheEntry(
                data_version=data_version,
                expires_at=now + self.CACHE_TTL_SECONDS,
                timeline=timeline,
                fx_currencies=fx_currencies,
                fx_version=converter.historic.version() if converter.historic else "",
                missing_metals=missing_metals,
            )
            return self._slice(timeline, query)

    @staticmethod
    def _empty(query: GainsTimelineQuery) -> GainsTimeline:
        if query.calculation_mode == GainsCalculationMode.SNAPSHOTS:
            return GainsTimeline(
                currency=query.base_currency,
                method=GainsMethod.SNAPSHOT_BOOK_BASIS,
                basis=GainsBasis.BOOK_BASIS,
            )
        return GainsTimeline(currency=query.base_currency)

    def _observed_until(
        self,
        snapshots: list[AssetSnapshot],
        query: GainsTimelineQuery,
        rates: CurrencyConverter,
        upper: date,
    ) -> Optional[date]:
        # values after a holder's last snapshot are carried forward, so the
        # series is only backed by data up to the day most of it was observed
        latest: dict[str, AssetSnapshot] = {}
        for snapshot in snapshots:
            if snapshot.moment.date() > upper:
                continue
            existing = latest.get(snapshot.holder)
            if existing is None or existing.moment <= snapshot.moment:
                latest[snapshot.holder] = snapshot
        observed: list[tuple[date, Dezimal]] = []
        for holder, snapshot in latest.items():
            if (
                snapshot.holder_deleted_at is not None
                and snapshot.holder_deleted_at <= upper
            ):
                continue
            value = Dezimal(0)
            for valuation in snapshot.valuations:
                if valuation.market_value <= 0 or not self._matches(
                    valuation.product_type,
                    valuation.asset_key,
                    query.assets,
                    valuation.portfolio_name,
                    valuation.equity_type,
                    valuation.wallet_id,
                ):
                    continue
                converted = rates.convert(
                    valuation.market_value, valuation.currency, query.base_currency
                )
                if converted is not None:
                    value += converted
            if value > 0:
                observed.append((snapshot.moment.date(), value))
        if not observed:
            return None
        total = sum((value for _, value in observed), Dezimal(0))
        covered = Dezimal(0)
        for day, value in sorted(observed, key=lambda item: item[0], reverse=True):
            covered += value
            if covered >= total * _OBSERVED_COVERAGE:
                return day
        return None

    async def _resolve_entity_ids(
        self, query: GainsTimelineQuery
    ) -> tuple[list[str], list[str]]:
        disabled = {
            str(entity.id)
            for entity in await self._entity_port.get_disabled_entities()
            if entity.id is not None
        }
        if query.entities is not None:
            entity_ids = [str(entity_id) for entity_id in query.entities]
        else:
            entity_ids = [
                str(entity.id)
                for entity in await self._entity_port.get_all()
                if entity.id is not None
            ]
        return sorted(set(entity_ids)), sorted(disabled.intersection(entity_ids))

    async def _currency_converter(
        self,
        query: GainsTimelineQuery,
        rates,
        snapshots: list[AssetSnapshot],
        flows: list[GainsFlow],
        settlements: list[GainsSettlement],
    ) -> tuple[CurrencyConverter, frozenset[str]]:
        currencies = {
            valuation.currency
            for snapshot in snapshots
            for valuation in snapshot.valuations
            if valuation.currency
        }
        currencies.update(
            currency
            for snapshot in snapshots
            for valuation in snapshot.valuations
            for currency in (
                valuation.cost_currency,
                *(currency for currency, _ in valuation.cost_parts),
            )
            if currency
        )
        currencies.update(flow.currency for flow in flows if flow.currency)
        currencies.update(
            settlement.currency for settlement in settlements if settlement.currency
        )
        currencies = {currency.upper() for currency in currencies}
        base = query.base_currency.upper()
        if (
            any(
                valuation.product_type == ProductType.COMMODITY
                for snapshot in snapshots
                for valuation in snapshot.valuations
            )
            and (currencies | {base}) - METAL_PRICE_CURRENCIES
        ):
            # metals are priced in euros and dollars only
            currencies.add(FX_HISTORY_BASE)
        fx_currencies = (
            frozenset(currencies | {base}) if currencies - {base} else frozenset()
        )
        historic = await self._historic_fx(fx_currencies)
        converter = CurrencyConverter(rates, historic)
        self._add_up_mixed_costs(snapshots, converter, query.base_currency)
        return converter, fx_currencies

    def _add_up_mixed_costs(
        self, snapshots: list[AssetSnapshot], rates: CurrencyConverter, currency: str
    ) -> None:
        """The same coin kept more than once with costs in several currencies:
        they are added up in the one the timeline is calculated in."""
        for snapshot in snapshots:
            for index, valuation in enumerate(snapshot.valuations):
                if not valuation.cost_parts:
                    continue
                costs = [
                    self._convert(
                        cost, cost_currency, currency, rates, snapshot.moment.date()
                    )
                    for cost_currency, cost in valuation.cost_parts
                ]
                known = all(cost is not None for cost in costs)
                snapshot.valuations[index] = replace(
                    valuation,
                    cost_basis=sum(costs, Dezimal(0)) if known else None,
                    cost_currency=currency if known else None,
                    cost_parts=(),
                )

    async def _historic_fx(
        self, currencies: frozenset[str]
    ) -> Optional[HistoricExchangeRates]:
        if self._historic_fx_provider is None or not currencies:
            return None
        try:
            return await self._historic_fx_provider.get_historic_rates(set(currencies))
        except Exception:
            self._log.exception("Failed to load historic exchange rates")
            return None

    def _revalued_before_cutoff(
        self,
        snapshots: list[AssetSnapshot],
        commodity_type: CommodityType,
        query: GainsTimelineQuery,
    ) -> bool:
        return any(
            snapshot.moment.date() < COMMODITY_HISTORIC_CUTOFF
            and valuation.commodity_type == commodity_type
            and self._is_historically_revaluable(valuation)
            and self._matches(valuation.product_type, valuation.asset_key, query.assets)
            for snapshot in snapshots
            for valuation in snapshot.valuations
        )

    async def _metal_prices_returned(
        self, commodity_types: frozenset[CommodityType]
    ) -> bool:
        """Whether a metal missing from a cached timeline can be priced now; the
        provider serves it from memory once loaded, so asking is cheap."""
        for commodity_type in commodity_types:
            try:
                if await self._metal_price_provider.get_price_history(commodity_type):
                    return True
            except Exception:
                self._log.exception("Failed to load the %s history", commodity_type)
        return False

    async def _historic_fx_version(self, currencies: frozenset[str]) -> str:
        # served from the dataset loader's memory, so checking it on a cache hit
        # is cheap and lets newly published rates replace a fallback timeline
        if not currencies:
            return ""
        historic = await self._historic_fx(currencies)
        return historic.version() if historic is not None else ""

    def _fx_days(
        self,
        snapshots: list[AssetSnapshot],
        query: GainsTimelineQuery,
        historic_fx: Optional[HistoricExchangeRates],
        yesterday: date,
    ) -> set[date]:
        """Days on which held foreign-currency valuations change value only
        because of the exchange rate, so the series moves between snapshots."""
        if historic_fx is None or not historic_fx.series:
            return set()
        base = query.base_currency.upper()
        by_holder: dict[str, list[AssetSnapshot]] = defaultdict(list)
        for snapshot in snapshots:
            by_holder[snapshot.holder].append(snapshot)
        days: set[date] = set()
        for holder_snapshots in by_holder.values():
            holder_snapshots.sort(key=lambda snapshot: snapshot.moment)
            for index, snapshot in enumerate(holder_snapshots):
                currencies = {
                    valuation.currency.upper()
                    for valuation in snapshot.valuations
                    if valuation.currency
                    and valuation.currency.upper() != base
                    and self._matches(
                        valuation.product_type,
                        valuation.asset_key,
                        query.assets,
                        valuation.portfolio_name,
                        valuation.equity_type,
                        valuation.wallet_id,
                    )
                }
                if not currencies:
                    continue
                end = (
                    holder_snapshots[index + 1].moment.date()
                    if index + 1 < len(holder_snapshots)
                    else yesterday
                )
                if snapshot.holder_deleted_at is not None:
                    end = min(end, snapshot.holder_deleted_at)
                days.update(
                    historic_fx.days_between(
                        currencies | {base},
                        snapshot.moment.date(),
                        min(end, yesterday),
                    )
                )
        return days

    async def _resolve_historic_rates(
        self,
        snapshots: list[AssetSnapshot],
        query: GainsTimelineQuery,
        yesterday: date,
    ) -> _HistoricRates:
        upper = min(query.to_date or yesterday, yesterday)
        commodity_types = sorted(
            {
                valuation.commodity_type
                for snapshot in snapshots
                if snapshot.moment.date() <= upper
                and snapshot.moment.date() < COMMODITY_HISTORIC_CUTOFF
                for valuation in snapshot.valuations
                if self._is_historically_revaluable(valuation)
                and self._matches(
                    valuation.product_type,
                    valuation.asset_key,
                    query.assets,
                    valuation.portfolio_name,
                    valuation.equity_type,
                    valuation.wallet_id,
                )
            },
            key=lambda commodity_type: commodity_type.value,
        )
        # dated pieces are carried back to their purchase from the same prices
        commodity_types = sorted(
            set(commodity_types)
            | {
                valuation.commodity_type
                for snapshot in snapshots
                for valuation in snapshot.valuations
                if valuation.commodity_type is not None
                and any(lot.purchase_date is not None for lot in valuation.lots)
                and self._matches(
                    valuation.product_type, valuation.asset_key, query.assets
                )
            }
            # a bounded range also groups the saves it leaves out
            | {
                group.commodity_type
                for group in self._metal_groups.values()
                if any(lot.purchase_date is not None for lot in group.terms.values())
            },
            key=lambda commodity_type: commodity_type.value,
        )
        if not commodity_types:
            return {}

        async def load(commodity_type: CommodityType) -> Optional[HistoricMetalRates]:
            try:
                return await self._metal_price_provider.get_price_history(
                    commodity_type
                )
            except Exception:
                self._log.exception("Failed to load the %s history", commodity_type)
                return None

        rates = await asyncio.gather(*(load(t) for t in commodity_types))
        return dict(zip(commodity_types, rates))

    def _calculate(
        self,
        query: GainsTimelineQuery,
        snapshots: list[AssetSnapshot],
        flows: list[GainsFlow],
        settlements: list[GainsSettlement],
        rates,
        historic: _HistoricRates,
        yesterday: date,
        history_by_key: Optional[_PriceHistory] = None,
        unvalued_transfer_in_ids: Optional[set[int]] = None,
        unvalued_transfer_out_ids: Optional[set[int]] = None,
        dated_holdings: Optional[_DatedHoldings] = None,
    ) -> GainsTimeline:
        upper = min(query.to_date or yesterday, yesterday)
        range_from = query.from_date
        bounded = range_from is not None
        history_by_key = history_by_key or {}
        unvalued_transfer_in_ids = unvalued_transfer_in_ids or set()
        unvalued_transfer_out_ids = unvalued_transfer_out_ids or set()
        dated_holdings = dated_holdings or _DatedHoldings()

        next_snapshots: dict[str, AssetSnapshot] = {}
        for snapshot in snapshots:
            if snapshot.moment.date() <= upper:
                continue
            existing = next_snapshots.get(snapshot.holder)
            if existing is None or snapshot.moment < existing.moment:
                next_snapshots[snapshot.holder] = snapshot
        snapshots = [
            snapshot for snapshot in snapshots if snapshot.moment.date() <= upper
        ]
        settlements = sorted(
            (
                settlement
                for settlement in settlements
                if settlement.moment.date() <= upper
                and self._matches(
                    settlement.product_type, settlement.asset_key, query.assets
                )
            ),
            key=lambda settlement: settlement.moment,
        )
        flows = sorted(
            (
                flow
                for flow in flows
                if flow.moment.date() <= upper
                and self._matches(
                    flow.product_type,
                    flow.asset_key,
                    query.assets,
                    flow.portfolio_name,
                    flow.equity_type,
                    flow.wallet_id,
                    flow.related_portfolios,
                )
            ),
            key=lambda flow: (
                flow.moment.date(),
                flow.transaction_type != TxType.SPLIT,
                flow.moment,
            ),
        )

        reconstructed_holders = self._hand_kept_holders(snapshots)
        self._reconstructed_holders = frozenset(reconstructed_holders)
        fixed_income_backfill = self._fixed_income_backfill(
            snapshots, flows, reconstructed_holders, query
        )
        # a piece first saved after the range still carries back into it
        commodity_carry, metal_history_missing = self._commodity_carry(historic, rates)

        seed_snapshots: dict[str, AssetSnapshot] = {}
        snapshots_by_day: dict[date, list[AssetSnapshot]] = defaultdict(list)
        for snapshot in snapshots:
            snapshot_day = snapshot.moment.date()
            if bounded and snapshot_day < range_from:
                existing = seed_snapshots.get(snapshot.holder)
                if existing is None or existing.moment <= snapshot.moment:
                    seed_snapshots[snapshot.holder] = snapshot
            else:
                snapshots_by_day[snapshot_day].append(snapshot)

        days = set(snapshots_by_day)
        days.update(self._commodity_days(snapshots, query.assets, historic, yesterday))
        days.update(self._fx_days(snapshots, query, rates.historic, yesterday))
        if query.accrue_fixed_income != FixedIncomeAccrual.NONE:
            days.update(self._fixed_income_days(snapshots, query.assets, yesterday))
        days.update(settlement.moment.date() for settlement in settlements)
        for backfill in fixed_income_backfill.values():
            days.update(days_between(backfill.start, backfill.end))
        replay_windows, replay_flow_days = self._replay_windows(
            flows,
            snapshots,
            query,
            yesterday,
            range_from,
            dated_flow_ids=dated_holdings.flow_ids,
        )
        days.update(replay_flow_days)
        # Pieces carried back long before anything else was recorded only move
        # with the metal price there, so that stretch is kept weekly: the
        # return compounds the same on the days kept.
        recorded = [day for day in days if day <= upper]
        recorded.extend(flow.moment.date() for flow in flows)
        dense_from = min(recorded) - _DAILY_CARRY_BACK if recorded else None
        carried_lots = [lot for carry in commodity_carry.values() for lot in carry.lots]
        first_start = min((lot.start for lot in carried_lots), default=None)
        for lot in carried_lots:
            end = min(lot.slot - timedelta(days=1), upper)
            if dense_from is not None and lot.start < dense_from:
                days.update(
                    days_between(lot.start, min(end, dense_from))[
                        ::_SPARSE_CARRY_BACK_STEP
                    ]
                )
                days.update(days_between(dense_from, end))
                # the day before a purchase closes the earlier pieces' stretch,
                # so the money it brings never dilutes their return
                if lot.start > first_start:
                    days.add(lot.start - timedelta(days=1))
            else:
                days.update(days_between(lot.start, end))
            days.add(lot.start)
        if bounded:
            days = {day for day in days if day >= range_from}
            if days or seed_snapshots or replay_windows:
                days.add(range_from)
        if days:
            grid_start = (
                max(min(days), dense_from) if dense_from is not None else min(days)
            )
            grid_end = max(days)
            day = grid_start
            while day <= grid_end:
                days.add(day)
                day += timedelta(days=1)
        output_days = sorted(days)
        if not output_days:
            return GainsTimeline(currency=query.base_currency)

        transfer_pairs = self._replay_transfer_pairs(flows)
        incoming_by_outgoing = {
            id(transfer_pairs[id(flow)]): flow
            for flow in flows
            if id(flow) in transfer_pairs
        }
        # what leaves a holding for another, until it arrives there
        journeys: dict[_AssetIdentity, list[tuple[date, date, Dezimal]]] = defaultdict(
            list
        )
        for flow in flows:
            outgoing = transfer_pairs.get(id(flow))
            if outgoing is not None and outgoing.quantity is not None:
                journeys[self._flow_identity(outgoing)].append(
                    (outgoing.moment.date(), flow.moment.date(), outgoing.quantity)
                )
        internal_transfer_flow_ids = self._internal_transfer_flow_ids(transfer_pairs)
        carried_transfer_books: dict[int, Dezimal] = {}
        fund_transfer_costs, fund_transfer_sources = self._detect_fund_transfers(
            snapshots, flows
        )
        provenance: set[GainsFlowProvenance] = set()
        if internal_transfer_flow_ids:
            provenance.add(GainsFlowProvenance.TRANSFER_PAIR)
        if replay_windows:
            provenance.add(GainsFlowProvenance.REPLAYED_POSITIONS)
        known_fixed_income_interest_payments = (
            self._known_fixed_income_interest_payments(flows, query.accrue_fixed_income)
        )

        current: dict[str, dict[_AssetIdentity, AssetValuation]] = {}
        last_snapshot_days: dict[_AssetIdentity, date] = {}
        deleted_at: dict[str, date] = {}
        replay_positions: dict[_AssetIdentity, _ReplayPosition] = {}
        replay_ended: set[_AssetIdentity] = set()
        orphan_sell_flow_ids: set[int] = set()
        orphan_income_flow_ids = (
            self._orphan_income_flow_ids(flows, snapshots) | unvalued_transfer_in_ids
        )
        replay_identity_by_key: dict[
            tuple[str, ProductType, str, str, str], _AssetIdentity
        ] = {self._identity_key(identity): identity for identity in replay_windows}
        replay_keys = {
            identity: key for key, identity in replay_identity_by_key.items()
        }
        flow_index = 0
        settlement_index = 0
        opening_values: dict[_AssetIdentity, Dezimal] = {}
        pending_market_flows: dict[_AssetIdentity, list[GainsFlow]] = defaultdict(list)
        pending_market_anchors: dict[_AssetIdentity, Optional[Dezimal]] = {}
        pending_fixed_income_flows: dict[_AssetIdentity, list[GainsFlow]] = defaultdict(
            list
        )
        observed_fixed_income_assets: set[_AssetIdentity] = set()
        # with trades shown on their day and no save after them yet
        dated_since_save: set[_AssetIdentity] = set()

        if bounded:
            for holder, snapshot in seed_snapshots.items():
                holder_assets: dict[_AssetIdentity, AssetValuation] = {}
                for valuation in snapshot.valuations:
                    if not self._matches(
                        valuation.product_type,
                        valuation.asset_key,
                        query.assets,
                        valuation.portfolio_name,
                        valuation.equity_type,
                        valuation.wallet_id,
                    ):
                        continue
                    identity = self._valuation_identity(holder, valuation)
                    holder_assets[identity] = valuation
                    last_snapshot_days[identity] = snapshot.moment.date()
                current[holder] = holder_assets
                if snapshot.holder_deleted_at is not None:
                    deleted_at[holder] = snapshot.holder_deleted_at
            for day in sorted(dated_holdings.by_day):
                if day >= range_from:
                    break
                for identity, valuation in dated_holdings.by_day[day].items():
                    seed = seed_snapshots.get(identity[0])
                    if seed is None or seed.moment.date() >= day:
                        continue
                    self._hold(current, identity, valuation)
                    last_snapshot_days[identity] = day
                    dated_since_save.add(identity)
            observed_fixed_income_assets.update(
                self._seed_pending_flows(
                    query,
                    range_from,
                    snapshots,
                    flows,
                    fixed_income_backfill,
                    replay_identity_by_key,
                    internal_transfer_flow_ids,
                    snapshots_by_day,
                    pending_market_flows,
                    pending_market_anchors,
                    pending_fixed_income_flows,
                    rates,
                    dated_holdings,
                )
            )
            while (
                flow_index < len(flows) and flows[flow_index].moment.date() < range_from
            ):
                flow = flows[flow_index]
                identity = self._flow_identity(flow)
                replay_identity = replay_identity_by_key.get(
                    self._identity_key(identity)
                )
                if (
                    replay_identity is not None
                    and replay_windows[replay_identity][0] <= flow.moment.date()
                    and id(flow) not in unvalued_transfer_in_ids
                ):
                    if flow.transaction_type == TxType.SPLIT:
                        self._apply_split_cash_in_lieu(
                            replay_positions, flow, replay_identity
                        )
                    else:
                        self._carry_replay_transfer_book(
                            replay_positions,
                            replay_identity_by_key,
                            transfer_pairs,
                            incoming_by_outgoing,
                            carried_transfer_books,
                            flow,
                            replay_identity,
                        )
                flow_index += 1
            while (
                settlement_index < len(settlements)
                and settlements[settlement_index].moment.date() < range_from
            ):
                settlement_index += 1
            opening_assets = self._flatten(current)
            self._apply_fixed_income_backfill(
                opening_assets, fixed_income_backfill, range_from
            )
            # a piece bought before the range opens with it, also when the
            # range starts on the day it was first saved
            self._apply_commodity_carry(
                opening_assets, commodity_carry, range_from, rates, through_slot=True
            )
            opening_keys = {self._identity_key(identity) for identity in opening_assets}
            for identity, position in replay_positions.items():
                if (
                    position.book_value > 0
                    and self._identity_key(identity) not in opening_keys
                ):
                    opening_assets[identity] = self._replay_valuation(
                        identity,
                        position,
                        range_from,
                        history_by_key,
                        rates,
                        query.base_currency,
                    )
            for identity, valuation in opening_assets.items():
                value = self._valuation_value(
                    identity,
                    valuation,
                    range_from,
                    query.accrue_fixed_income,
                    query.base_currency,
                    rates,
                    known_fixed_income_interest_payments,
                    defaultdict(set),
                    historic,
                )
                if value is not None:
                    opening_values[identity] = value

        previous_assets: dict[_AssetIdentity, AssetValuation] = {}
        previous_asset_values: dict[_AssetIdentity, Dezimal] = dict(opening_values)
        contributions = _Ledger()
        previous_values: dict[ProductType, Dezimal] = defaultdict(lambda: Dezimal(0))
        indices: dict[ProductType, Dezimal] = defaultdict(lambda: Dezimal(100))
        opening_by_type = self._sum_by_type(opening_values)
        opening_total = sum(opening_by_type.values(), Dezimal(0))
        previous_total = Dezimal(0)
        total_index = Dezimal(100)
        if bounded:
            previous_values.update(opening_by_type)
            previous_total = opening_total
            previous_assets = self._flatten(current)
            self._apply_fixed_income_backfill(
                previous_assets, fixed_income_backfill, range_from
            )
            self._apply_commodity_carry(
                previous_assets, commodity_carry, range_from, rates, through_slot=True
            )
            previous_keys = {
                self._identity_key(identity) for identity in previous_assets
            }
            for identity, position in replay_positions.items():
                if (
                    position.book_value > 0
                    and self._identity_key(identity) not in previous_keys
                ):
                    previous_assets[identity] = self._replay_valuation(
                        identity,
                        position,
                        range_from,
                        history_by_key,
                        rates,
                        query.base_currency,
                    )
            for identity in previous_assets:
                last_snapshot_days.setdefault(identity, range_from)
        daily_net_flows: list[tuple[date, Dezimal]] = []
        unreconciled_flows: dict[_AssetIdentity, list[GainsFlow]] = defaultdict(list)
        pending_period_flows: dict[_AssetIdentity, Dezimal] = defaultdict(
            lambda: Dezimal(0)
        )
        # what the return counts as money in or out, which is not always the cost
        # the contributions record
        return_flows = _Ledger()
        recognized_fixed_income_interest_days: dict[_AssetIdentity, set[date]] = (
            defaultdict(set)
        )
        transfer_exit_sources: set[_AssetIdentity] = set()
        transfer_out_quantities: dict[_AssetIdentity, tuple[Dezimal, Dezimal]] = {}
        transfer_transitions: list[_TransferTransition] = []
        suppressed_transfer_sources: set[_AssetIdentity] = set()
        internal_transfer_targets: set[tuple[str, ProductType, str, str, str]] = set()
        points: list[GainsTimelinePoint] = []
        # nothing that changes from one day to the next by itself
        can_repeat = not (
            historic
            or commodity_carry
            or fixed_income_backfill
            or query.accrue_fixed_income != FixedIncomeAccrual.NONE
        )
        eventful_days = set(snapshots_by_day)
        eventful_days.update(flow.moment.date() for flow in flows)
        eventful_days.update(settlement.moment.date() for settlement in settlements)
        eventful_days.update(
            split_day for splits in self._splits_by_key.values() for split_day in splits
        )
        eventful_days.update(
            tail_end + timedelta(days=1)
            for _, _, tail_end in replay_windows.values()
            if tail_end < date.max
        )
        still: Optional[_StillDay] = None

        for day in output_days:
            if day in eventful_days or any(
                day >= holder_deleted_at and current.get(holder)
                for holder, holder_deleted_at in deleted_at.items()
            ):
                still = None
            if still is not None and still.is_same_on(day):
                points.append(still.repeat_on(day))
                continue
            changed_holders: set[str] = set()
            replay_handover: set[_AssetIdentity] = set()
            replay_touched_today = False
            observed_snapshot_days_today: dict[_AssetIdentity, date] = {}
            observed_moments_today: dict[_AssetIdentity, datetime] = {}
            for snapshot in sorted(
                snapshots_by_day.get(day, []), key=lambda snapshot: snapshot.moment
            ):
                holder_assets: dict[_AssetIdentity, AssetValuation] = {}
                previous_holder_assets = current.get(snapshot.holder, {})
                for valuation in snapshot.valuations:
                    if not self._matches(
                        valuation.product_type,
                        valuation.asset_key,
                        query.assets,
                        valuation.portfolio_name,
                        valuation.equity_type,
                        valuation.wallet_id,
                    ):
                        continue
                    identity = self._valuation_identity(snapshot.holder, valuation)
                    observed_snapshot_days_today[identity] = snapshot.moment.date()
                    observed_moments_today[identity] = snapshot.moment
                    replay_identity = replay_identity_by_key.get(
                        self._identity_key(identity)
                    )
                    if (
                        replay_identity is not None
                        and replay_identity not in replay_ended
                    ):
                        replay_ended.add(replay_identity)
                        replay_handover.add(identity)
                        unreconciled_flows.pop(replay_identity, None)
                    holder_assets[identity] = self._retain_fixed_income_terms(
                        previous_holder_assets.get(identity), valuation
                    )
                    if identity not in previous_holder_assets:
                        carried = fund_transfer_costs.get(self._identity_key(identity))
                        if carried is not None:
                            current_valuation = holder_assets[identity]
                            holder_assets[identity] = replace(
                                current_valuation, cost_basis=carried
                            )
                current[snapshot.holder] = holder_assets
                if snapshot.holder_deleted_at is not None:
                    deleted_at[snapshot.holder] = snapshot.holder_deleted_at
                changed_holders.add(snapshot.holder)

            for holder, holder_deleted_at in deleted_at.items():
                if day >= holder_deleted_at and current.get(holder):
                    current[holder] = {}
                    changed_holders.add(holder)

            dated_today = dated_holdings.by_day.get(day, {})
            for identity, valuation in dated_today.items():
                self._hold(current, identity, valuation)
                observed_snapshot_days_today[identity] = day
            dated_since_save.update(dated_today)

            period_flows: dict[_AssetIdentity, Dezimal] = defaultdict(
                lambda: Dezimal(0)
            )
            while flow_index < len(flows) and flows[flow_index].moment.date() <= day:
                flow = flows[flow_index]
                identity = self._flow_identity(flow)
                replay_identity = replay_identity_by_key.get(
                    self._identity_key(identity)
                )
                replay_active = (
                    replay_identity is not None
                    and replay_identity not in replay_ended
                    and replay_windows[replay_identity][0]
                    <= flow.moment.date()
                    <= replay_windows[replay_identity][1]
                )
                if replay_active:
                    if flow.transaction_type == TxType.SPLIT:
                        self._apply_split_cash_in_lieu(
                            replay_positions, flow, replay_identity
                        )
                    elif id(flow) not in unvalued_transfer_in_ids:
                        removed = self._carry_replay_transfer_book(
                            replay_positions,
                            replay_identity_by_key,
                            transfer_pairs,
                            incoming_by_outgoing,
                            carried_transfer_books,
                            flow,
                            replay_identity,
                            orphan_sell_flow_ids=orphan_sell_flow_ids,
                        )
                        if (
                            id(flow) in unvalued_transfer_out_ids
                            and removed is not None
                            and removed > 0
                        ):
                            # no price to mark the move, so it leaves at book
                            flow.amount = removed
                    replay_touched_today = True
                if flow.product_type in _FIXED_INCOME_TYPES:
                    pending_fixed_income_flows[identity].append(flow)
                elif id(flow) in internal_transfer_flow_ids:
                    if not replay_active and flow.quantity is not None:
                        # the amount nets against its pair, but the quantity still
                        # has to reconcile the position once the snapshot catches up
                        self._defer_market_flow(
                            pending_market_flows,
                            pending_market_anchors,
                            identity,
                            flow,
                            previous_assets,
                            last_snapshot_days.get(identity, day),
                        )
                else:
                    if replay_active:
                        self._record_flow(
                            flow,
                            identity,
                            period_flows,
                            contributions,
                            unreconciled_flows,
                            query.base_currency,
                            rates,
                            query.accrue_fixed_income,
                            provenance,
                            orphan_sell_flow_ids,
                            orphan_income_flow_ids,
                        )
                    elif self._requires_market_position_observation(flow):
                        self._defer_market_flow(
                            pending_market_flows,
                            pending_market_anchors,
                            identity,
                            flow,
                            previous_assets,
                            last_snapshot_days.get(identity, day),
                        )
                    else:
                        self._record_flow(
                            flow,
                            identity,
                            period_flows,
                            contributions,
                            unreconciled_flows,
                            query.base_currency,
                            rates,
                            query.accrue_fixed_income,
                            provenance,
                            orphan_sell_flow_ids,
                            orphan_income_flow_ids,
                        )
                if flow.transaction_type in _INFLOW_TYPES:
                    transfer_exit_sources.discard(identity)
                    suppressed_transfer_sources.discard(identity)
                    transfer_out_quantities.pop(identity, None)
                if flow.transaction_type in _TRANSFER_OUT_TYPES:
                    if self._is_full_transfer_exit(
                        flow,
                        previous_assets.get(identity),
                        transfer_out_quantities,
                        identity,
                    ):
                        transfer_exit_sources.add(identity)
                elif flow.transaction_type in _TRANSFER_IN_TYPES:
                    outgoing = transfer_pairs.get(id(flow))
                    if outgoing is not None and flow.quantity is not None:
                        target_previous = previous_assets.get(identity)
                        target_quantity = (
                            target_previous.quantity
                            if target_previous is not None
                            and target_previous.quantity is not None
                            else Dezimal(0)
                        )
                        transfer_transitions.append(
                            _TransferTransition(
                                source=self._flow_identity(outgoing),
                                target=identity,
                                target_required_quantity=target_quantity
                                + flow.quantity,
                            )
                        )
                        internal_transfer_targets.add(self._identity_key(identity))
                flow_index += 1

            settlement_identities: set[_AssetIdentity] = set()
            while (
                settlement_index < len(settlements)
                and settlements[settlement_index].moment.date() <= day
            ):
                settlement = settlements[settlement_index]
                identity = (
                    settlement.holder,
                    settlement.product_type,
                    settlement.asset_key,
                    settlement.currency,
                    "",
                    "",
                    "",
                )
                converted = self._convert(
                    -settlement.net_proceeds,
                    settlement.currency,
                    query.base_currency,
                    rates,
                    settlement.moment.date(),
                )
                if converted is not None:
                    period_flows[identity] += converted
                    contributions[identity] += converted
                    provenance.add(GainsFlowProvenance.SETTLEMENT)
                else:
                    provenance.add(GainsFlowProvenance.UNKNOWN)
                current.get(settlement.holder, {}).pop(identity, None)
                settlement_identities.add(identity)
                settlement_index += 1

            current_assets = self._flatten(current)
            backfilled_today = self._apply_fixed_income_backfill(
                current_assets, fixed_income_backfill, day
            )
            self._apply_commodity_carry(current_assets, commodity_carry, day, rates)
            settled_replay: set[_AssetIdentity] = set()
            if settlement_identities:
                settled_keys = {
                    self._identity_key(identity) for identity in settlement_identities
                }
                for identity, position in replay_positions.items():
                    if (
                        identity not in replay_ended
                        and self._identity_key(identity) in settled_keys
                    ):
                        replay_ended.add(identity)
                        if position.book_value > 0:
                            settlement_value = self._convert(
                                position.book_value,
                                identity[3],
                                query.base_currency,
                                rates,
                                day,
                            )
                            if settlement_value is not None:
                                period_flows[identity] -= settlement_value
                                contributions[identity] -= settlement_value
                                provenance.add(GainsFlowProvenance.SETTLEMENT)
                        settled_replay.add(identity)
            for identity in settled_replay:
                replay_positions.pop(identity, None)
            identities_by_key = defaultdict(list)
            for identity in current_assets:
                identities_by_key[self._identity_key(identity)].append(identity)
            day_estimated = False
            for identity, position in replay_positions.items():
                if identity in replay_ended:
                    continue
                window = replay_windows.get(identity)
                if (
                    position.book_value <= 0
                    and (window is None or day > window[2])
                    and position.in_flight_at(day)[1] <= 0
                ):
                    continue
                same_key = identities_by_key.get(replay_keys[identity])
                if same_key:
                    snapshot_identity = self._snapshot_identity_for_replay(
                        identity, same_key
                    )
                    if snapshot_identity is None:
                        continue
                    overlaid = self._overlay_replay_on_snapshot(
                        current_assets[snapshot_identity],
                        position,
                        day,
                        history_by_key,
                        observed_snapshot_days_today.get(
                            snapshot_identity,
                            last_snapshot_days.get(snapshot_identity, day),
                        ),
                        rates,
                    )
                    if overlaid is not None:
                        current_assets[snapshot_identity] = overlaid
                    continue
                current_assets[identity] = self._replay_valuation(
                    identity, position, day, history_by_key, rates, query.base_currency
                )
                if position.unpriced:
                    day_estimated = True
            pending_transfer_targets = {
                transition.target
                for transition in transfer_transitions
                if not transition.resolved
            }
            newly_suppressed, resolved_transfer_targets = (
                self._resolve_transfer_transitions(
                    transfer_transitions, current_assets, transfer_exit_sources
                )
            )
            suppressed_transfer_sources.update(newly_suppressed)
            for identity in newly_suppressed:
                # the stale source is gone for good, so its legs can never be
                # observed and must not hold the series back
                pending_market_flows.pop(identity, None)
                pending_market_anchors.pop(identity, None)
            for identity in suppressed_transfer_sources:
                replayed = replay_positions.get(identity)
                if replayed is not None and replayed.in_flight_at(day)[1] > 0:
                    continue
                source = current_assets.pop(identity, None)
                if source is None or source.quantity is None or source.quantity <= 0:
                    continue
                travelling = sum(
                    (
                        quantity
                        for left_on, arrives_on, quantity in journeys[identity]
                        if left_on <= day < arrives_on
                    ),
                    Dezimal(0),
                )
                if travelling <= 0:
                    continue
                # one leg arrived and others have not: the source keeps them
                share = min(travelling / source.quantity, Dezimal(1))
                current_assets[identity] = replace(
                    source,
                    market_value=source.market_value * share,
                    cost_basis=source.cost_basis * share
                    if source.cost_basis is not None
                    else None,
                )
            observed_fixed_income_assets.update(
                identity
                for identity, valuation in current_assets.items()
                if valuation.product_type in _FIXED_INCOME_TYPES
            )
            recorded_fixed_income_flows = self._record_ready_fixed_income_flows(
                pending_fixed_income_flows,
                current_assets,
                period_flows,
                contributions,
                unreconciled_flows,
                previous_assets,
                observed_fixed_income_assets,
                query.base_currency,
                rates,
                query.accrue_fixed_income,
                provenance,
                day,
                settled=settlement_identities,
            )
            for flow in recorded_fixed_income_flows:
                if flow.transaction_type == TxType.INTEREST:
                    recognized_fixed_income_interest_days[
                        self._flow_identity(flow)
                    ].add(flow.moment.date())
            current_values: dict[_AssetIdentity, Dezimal] = {}
            current_costs: dict[_AssetIdentity, Dezimal] = {}
            for identity, valuation in current_assets.items():
                value, cost = valuation.market_value, valuation.cost_basis
                if (
                    query.accrue_fixed_income != FixedIncomeAccrual.NONE
                    or valuation.currency != query.base_currency
                    or valuation.cost_currency is not None
                    or valuation.commodity_type is not None
                ):
                    value = self._valuation_value(
                        identity,
                        valuation,
                        day,
                        query.accrue_fixed_income,
                        query.base_currency,
                        rates,
                        known_fixed_income_interest_payments,
                        recognized_fixed_income_interest_days,
                        historic,
                    )
                    cost = self._converted_cost(
                        valuation, query.base_currency, rates, day
                    )
                if value is not None:
                    current_values[identity] = value
                if cost is not None:
                    current_costs[identity] = cost

            changed_identities = set(settlement_identities)
            changed_identities.update(dated_today)
            for holder in changed_holders:
                changed_identities.update(
                    identity for identity in previous_assets if identity[0] == holder
                )
                changed_identities.update(
                    identity for identity in current_assets if identity[0] == holder
                )
            transfer_reconciliation_identities = (
                transfer_exit_sources
                | pending_transfer_targets
                | resolved_transfer_targets
                | newly_suppressed
            )
            # reconciled transfer legs are exempt from inference, but their own
            # recorded trades still have to be booked once the position moves
            observed_identities = (
                changed_identities | transfer_reconciliation_identities
            )
            changed_identities.difference_update(transfer_reconciliation_identities)
            self._record_observed_market_flows(
                pending_market_flows,
                pending_market_anchors,
                day,
                observed_identities,
                previous_assets,
                current_assets,
                period_flows,
                contributions,
                unreconciled_flows,
                query.base_currency,
                rates,
                query.accrue_fixed_income,
                provenance,
                replay_keys={
                    self._identity_key(identity) for identity in replay_handover
                },
                excluded_flow_ids=internal_transfer_flow_ids,
                upcoming_snapshots=snapshots_by_day,
            )
            # only trades still settling can explain a snapshot that did not move
            in_flight_market_identities = {
                identity
                for identity, pending in pending_market_flows.items()
                if self._has_in_flight_market_flow(pending, day)
            }
            unobserved_market_snapshot_identities = {
                identity
                for identity in changed_identities
                if identity in in_flight_market_identities
                and identity not in dated_since_save
                and not self._market_position_change_is_observed(
                    previous_assets.get(identity),
                    current_assets.get(identity),
                )
            }
            dated_since_save = {
                identity
                for identity in dated_since_save
                if identity[0] not in changed_holders
            }
            has_only_unobserved_market_snapshot_changes = (
                bool(in_flight_market_identities)
                and bool(changed_holders)
                and not (changed_identities - unobserved_market_snapshot_identities)
            )
            for identity in transfer_reconciliation_identities:
                unreconciled_flows.pop(identity, None)
            for identity in changed_identities:
                if identity in backfilled_today or self._is_metal_group(identity):
                    # the carried-back holding already explains the snapshot, and
                    # a metal group's moves are booked below
                    unreconciled_flows.pop(identity, None)
                    continue
                if identity in replay_handover:
                    identity_key = self._identity_key(identity)
                    replay_identity = replay_identity_by_key.get(identity_key)
                    handed_over = current_assets.get(identity)
                    # an exchange may not tell what its coins cost nor that some
                    # were moved: only the units it shows can say so
                    is_exchange_coin = (
                        identity[0] not in reconstructed_holders
                        and handed_over is not None
                        and handed_over.product_type == ProductType.CRYPTO
                        and handed_over.cost_basis is None
                    )
                    hands_over_holding = (
                        is_exchange_coin or identity[0] in reconstructed_holders
                    ) and identity_key not in internal_transfer_targets
                    handover_quantity = Dezimal(0)
                    handover_book = Dezimal(0)
                    if hands_over_holding:
                        # trades dated on the first save are not replayed; the
                        # save shows them, so they are booked with the handover
                        shown = pending_market_flows.pop(identity, [])
                        pending_market_anchors.pop(identity, None)
                        if is_exchange_coin:
                            # a deposit without a value is not replayed
                            replay_positions.setdefault(
                                replay_identity, _ReplayPosition()
                            )
                            # except the ones made after the account was read
                            read_at = observed_moments_today[identity]
                            later = [flow for flow in shown if flow.moment > read_at]
                            shown = [flow for flow in shown if flow.moment <= read_at]
                            if later:
                                pending_market_flows[identity] = later
                                pending_market_anchors[identity] = handed_over.quantity
                        for flow in shown:
                            self._record_flow(
                                flow,
                                identity,
                                period_flows,
                                contributions,
                                unreconciled_flows,
                                query.base_currency,
                                rates,
                                query.accrue_fixed_income,
                                provenance,
                            )
                            handover_quantity += self._adjusted_quantity(
                                flow, self._signed_flow_quantity(flow)
                            ) or Dezimal(0)
                            handover_book += (
                                self._transaction_cash(flow) or Dezimal(0)
                            ) + self._fee_cost(flow)
                    unexplained = (
                        self._unexplained_holding_flows(
                            handed_over,
                            current_values.get(identity),
                            replay_positions.get(replay_identity)
                            if replay_identity is not None
                            else None,
                            day,
                            query.base_currency,
                            rates,
                            handover_quantity,
                            handover_book,
                        )
                        if hands_over_holding
                        else None
                    )
                    if unexplained is not None:
                        flow, contribution = unexplained
                        if flow != 0 or contribution != 0:
                            period_flows[identity] += flow
                            contributions[identity] += contribution
                            provenance.add(GainsFlowProvenance.QUANTITY_RESIDUAL)
                        unreconciled_flows.pop(identity, None)
                        continue
                    replay_book = (
                        replay_positions[replay_identity].book_value
                        if replay_identity is not None
                        and replay_identity in replay_positions
                        else None
                    )
                    if (
                        replay_book is not None
                        and replay_book > 0
                        and handed_over is not None
                        and handed_over.cost_basis is not None
                        and identity_key not in internal_transfer_targets
                    ):
                        stored_cost = self._converted_cost(
                            handed_over, query.base_currency, rates, day
                        )
                        # the replayed book is native, the stored cost is converted
                        replay_book = self._convert(
                            replay_book,
                            replay_identity[3],
                            query.base_currency,
                            rates,
                            day,
                        )
                        correction = (
                            stored_cost - replay_book
                            if stored_cost is not None and replay_book is not None
                            else Dezimal(0)
                        )
                        period_flows[identity] += correction
                        contributions[identity] += correction
                        if correction != 0:
                            provenance.add(
                                GainsFlowProvenance.NET_CONTRIBUTION_FALLBACK
                            )
                    unreconciled_flows.pop(identity, None)
                    continue
                identity_key = self._identity_key(identity)
                if (
                    identity_key in fund_transfer_sources
                    or identity_key in fund_transfer_costs
                ):
                    unreconciled_flows.pop(identity, None)
                    continue
                replay_identity = replay_identity_by_key.get(identity_key)
                if (
                    replay_identity is not None
                    and replay_identity not in replay_ended
                    and replay_identity in replay_positions
                ):
                    # replay already applied these flows to the book, so a
                    # snapshot elsewhere in the holder must not re-infer them
                    unreconciled_flows.pop(identity, None)
                    continue
                inferred, inferred_provenance = self._inferred_flow(
                    identity,
                    previous_assets.get(identity),
                    current_assets.get(identity),
                    previous_values_by_asset=current_values,
                    prior_values_by_asset=previous_asset_values,
                    flows=unreconciled_flows.get(identity, []),
                    has_settlement=identity in settlement_identities,
                    target_currency=query.base_currency,
                    rates=rates,
                    previous_day=last_snapshot_days.get(identity),
                    current_day=day,
                )
                pending = pending_market_flows.get(identity)
                previous = previous_assets.get(identity)
                current_valuation = current_assets.get(identity)
                if (
                    inferred is not None
                    and inferred_provenance == GainsFlowProvenance.QUANTITY_RESIDUAL
                    and pending
                    and previous is not None
                    and current_valuation is not None
                    and previous.quantity is not None
                    and current_valuation.quantity is not None
                ):
                    unit_value = self._unit_value(
                        current_valuation.quantity,
                        current_values.get(identity, Dezimal(0)),
                        previous.quantity,
                        previous_asset_values.get(identity, Dezimal(0)),
                    )
                    match = self._pending_residual_match(
                        pending,
                        inferred,
                        unit_value,
                        day,
                        previous,
                        current_valuation,
                        last_snapshot_days.get(identity),
                    )
                    if match is not None:
                        original, fraction = match
                        matched = self._proportional_flow(original, fraction)
                        self._record_flow(
                            matched,
                            identity,
                            period_flows,
                            contributions,
                            unreconciled_flows,
                            query.base_currency,
                            rates,
                            query.accrue_fixed_income,
                            provenance,
                        )
                        if fraction < 1:
                            remainder = self._proportional_flow(original, 1 - fraction)
                            pending[:] = [
                                remainder if flow is original else flow
                                for flow in pending
                            ]
                        else:
                            pending[:] = [
                                flow for flow in pending if flow is not original
                            ]
                        if pending:
                            anchor = pending_market_anchors.get(identity)
                            quantity = self._adjusted_quantity(
                                matched, self._signed_flow_quantity(matched)
                            )
                            if anchor is not None and quantity is not None:
                                pending_market_anchors[identity] = anchor + quantity
                        else:
                            pending_market_flows.pop(identity, None)
                            pending_market_anchors.pop(identity, None)
                        provenance.add(GainsFlowProvenance.QUANTITY_RESIDUAL)
                        inferred, inferred_provenance = self._inferred_flow(
                            identity,
                            previous,
                            current_valuation,
                            previous_values_by_asset=current_values,
                            prior_values_by_asset=previous_asset_values,
                            flows=unreconciled_flows.get(identity, []),
                            has_settlement=identity in settlement_identities,
                            target_currency=query.base_currency,
                            rates=rates,
                            previous_day=last_snapshot_days.get(identity),
                            current_day=day,
                        )
                if inferred is not None:
                    period_flow = inferred
                    contribution = inferred
                    if (
                        inferred_provenance == GainsFlowProvenance.OPENING_BASIS
                        and identity[0] in reconstructed_holders
                    ):
                        # hand-entered holdings start the return at what they
                        # are worth, while their cost is still contributed
                        period_flow = current_values.get(identity, inferred)
                    elif (
                        inferred_provenance == GainsFlowProvenance.QUANTITY_RESIDUAL
                        and identity[0] in reconstructed_holders
                        and previous is None
                    ):
                        # a holding first saved with trades of that day that
                        # explain part of it: the rest enters at what it is
                        # worth but contributes the cost the holding gives it
                        unexplained_cost = self._unexplained_opening_cost(
                            current_valuation,
                            unreconciled_flows.get(identity, []),
                            query.base_currency,
                            rates,
                            day,
                        )
                        if unexplained_cost is not None:
                            contribution = unexplained_cost
                    period_flows[identity] += period_flow
                    contributions[identity] += contribution
                    if inferred_provenance is not None and inferred != 0:
                        provenance.add(inferred_provenance)
                unreconciled_flows.pop(identity, None)

            self._record_metal_moves(
                day,
                commodity_carry,
                previous_assets,
                current_assets,
                current_values,
                lambda identity, valuation: self._valuation_value(
                    identity,
                    valuation,
                    day,
                    query.accrue_fixed_income,
                    query.base_currency,
                    rates,
                    known_fixed_income_interest_payments,
                    recognized_fixed_income_interest_days,
                    historic,
                ),
                period_flows,
                contributions,
                query.base_currency,
                rates,
                provenance,
                # what the range opens with is already part of its opening
                opening_day=bounded and day == range_from,
            )

            for identity, value in period_flows.items():
                pending_period_flows[identity] += value
                return_flows[identity] += value

            day_flow = sum(period_flows.values(), Dezimal(0))
            if day_flow != 0:
                daily_net_flows.append((day, day_flow))

            replay_window_open = any(
                window[0] <= day <= window[2] and identity not in replay_ended
                for identity, window in replay_windows.items()
            )
            should_emit = not has_only_unobserved_market_snapshot_changes and (
                bool(current_values)
                or bool(settlement_identities)
                or replay_touched_today
                or replay_window_open
                # hold the series flat while nothing is invested, unless money is
                # in flight to a position we haven't seen in a snapshot yet
                or (
                    bool(points)
                    and not self._has_unobserved_inflow(
                        unreconciled_flows,
                        pending_fixed_income_flows,
                        day - timedelta(days=_INFLOW_SETTLE_DAYS),
                    )
                )
                or (
                    bool(previous_asset_values)
                    and bool(changed_identities)
                    and not self._has_unobserved_inflow(
                        unreconciled_flows, pending_fixed_income_flows
                    )
                )
            )
            last_snapshot_days.update(observed_snapshot_days_today)
            if not should_emit:
                still = None
                previous_assets = current_assets
                previous_asset_values = current_values
                continue

            bucket_values = self._sum_by_type(current_values)
            bucket_costs = self._sum_by_type(current_costs)
            bucket_flows = self._sum_by_type(pending_period_flows)
            bucket_contributions = contributions.by_type()
            bucket_return_flows = return_flows.by_type()
            product_types = (
                set(bucket_values)
                | set(bucket_costs)
                | set(bucket_flows)
                | set(bucket_contributions)
                | set(previous_values)
            )
            breakdown: dict[str, GainsMetrics] = {}
            for product_type in sorted(product_types, key=lambda item: item.value):
                value = bucket_values.get(product_type, Dezimal(0))
                previous = previous_values[product_type]
                period_flow = bucket_flows.get(product_type, Dezimal(0))
                period_return = self._period_return(value, period_flow, previous)
                indices[product_type] = indices[product_type] * (1 + period_return)
                net_flows = bucket_contributions.get(product_type, Dezimal(0))
                if bounded:
                    gain = (
                        value
                        - opening_by_type.get(product_type, Dezimal(0))
                        - net_flows
                    )
                else:
                    gain = value - net_flows
                breakdown[product_type.value] = GainsMetrics(
                    value=value,
                    cost_basis=bucket_costs.get(product_type, Dezimal(0)),
                    net_contributions=net_flows,
                    gain=gain,
                    period_return=period_return,
                    index=indices[product_type],
                    net_return_flows=bucket_return_flows.get(product_type, Dezimal(0)),
                )
                previous_values[product_type] = value

            total_value = sum_of(bucket_values.values())
            total_cost = sum_of(bucket_costs.values())
            total_flow = sum_of(bucket_flows.values())
            total_contributions = sum_of(bucket_contributions.values())
            total_return = self._period_return(total_value, total_flow, previous_total)
            total_index = total_index * (1 + total_return)
            total_gain = (
                total_value - opening_total - total_contributions
                if bounded
                else total_value - total_contributions
            )
            points.append(
                GainsTimelinePoint(
                    date=day,
                    metrics=GainsMetrics(
                        value=total_value,
                        cost_basis=total_cost,
                        net_contributions=total_contributions,
                        gain=total_gain,
                        period_return=total_return,
                        index=total_index,
                        net_return_flows=sum_of(bucket_return_flows.values()),
                    ),
                    breakdown=breakdown,
                    estimated=day_estimated,
                )
            )
            previous_total = total_value
            previous_assets = current_assets
            previous_asset_values = current_values
            pending_period_flows.clear()
            if still is not None:
                still = still.moved_to(points[-1])
            elif (
                can_repeat
                and not pending_fixed_income_flows
                and not (pending_market_flows and transfer_reconciliation_identities)
                and not any(
                    day < settles_on
                    for position in replay_positions.values()
                    for settles_on, _, _ in position.in_flight
                )
                and (
                    current_values
                    or not self._has_unobserved_inflow(
                        unreconciled_flows,
                        pending_fixed_income_flows,
                        day - timedelta(days=_INFLOW_SETTLE_DAYS),
                    )
                )
            ):
                currencies = {query.base_currency.upper()} | {
                    currency.upper()
                    for valuation in current_assets.values()
                    for currency in (valuation.currency, valuation.cost_currency)
                    if currency
                }
                still = _StillDay(
                    point=points[-1],
                    prices=[
                        history_by_key[identity[1:3]]
                        for identity, position in replay_positions.items()
                        if identity not in replay_ended
                        # without units of its own it can still be added to a
                        # snapshot that has them
                        and (position.quantity != 0 or position.book_value > 0)
                        and identity[1:3] in history_by_key
                    ],
                    currencies=sorted(currencies)
                    if rates.historic is not None and len(currencies) > 1
                    else [],
                    historic=rates.historic,
                ).moved_to(points[-1])

        stale_before = upper - timedelta(
            days=min(_INFLOW_SETTLE_DAYS, (upper - date.min).days)
        )
        stale_pending = any(
            flow.transaction_type in HOLDING_TRADE_TX_TYPES
            and flow.moment.date() <= stale_before
            and not self._confirmed_after_range(
                identity, flow, previous_assets.get(identity), next_snapshots
            )
            for identity, pending in pending_market_flows.items()
            for flow in pending
        )
        stale_unprocessed = any(
            flow.transaction_type in HOLDING_TRADE_TX_TYPES
            and self._requires_market_position_observation(flow)
            and id(flow) not in internal_transfer_flow_ids
            and flow.moment.date() <= stale_before
            and not self._confirmed_after_range(
                self._flow_identity(flow),
                flow,
                previous_assets.get(self._flow_identity(flow)),
                next_snapshots,
            )
            for flow in flows[flow_index:]
        )
        if stale_pending or stale_unprocessed:
            provenance.add(GainsFlowProvenance.UNKNOWN)
        quality, warnings = self._hybrid_quality(provenance)
        if orphan_sell_flow_ids:
            warnings.append(GainsWarning.ORPHAN_SELLS)
        if metal_history_missing:
            warnings.append(GainsWarning.METAL_HISTORY_UNAVAILABLE)
            if quality == GainsQuality.COMPLETE:
                quality = GainsQuality.ESTIMATED
        xirr: Optional[Dezimal] = None
        annualized_xirr: Optional[Dezimal] = None
        not_applicable_reasons: list[GainsNotApplicableReason] = []
        if len(points) >= 2:
            if GainsFlowProvenance.UNKNOWN in provenance:
                not_applicable_reasons.append(
                    GainsNotApplicableReason.IRR_UNVALUED_FLOWS
                )
            else:
                xirr = self._xirr(points, daily_net_flows)
                annualized_xirr = self._annualized_xirr(xirr, points)
        return GainsTimeline(
            currency=query.base_currency,
            points=points,
            quality=quality,
            xirr=xirr,
            annualized_xirr=annualized_xirr,
            opening_value=opening_total if bounded else None,
            warnings=warnings,
            not_applicable_reasons=not_applicable_reasons,
        )

    @staticmethod
    def _annualized_xirr(
        xirr: Optional[Dezimal], points: list[GainsTimelinePoint]
    ) -> Optional[Dezimal]:
        if xirr is None:
            return None
        days = (points[-1].date - points[0].date).days
        if days < 30:
            return None
        years = days / 365.25
        factor = (1.0 + float(xirr)) ** years
        if not math.isfinite(factor):
            return None
        return Dezimal(str(round(factor - 1.0, 10)))

    @staticmethod
    def _xirr(
        points: list[GainsTimelinePoint],
        daily_net_flows: list[tuple[date, Dezimal]],
    ) -> Optional[Dezimal]:
        start = points[0]
        end = points[-1]
        cash_flows: list[tuple[date, float]] = []
        start_value = float(start.metrics.value)
        if start_value > 0:
            cash_flows.append((start.date, -start_value))
        for day, flow in daily_net_flows:
            amount = float(flow)
            if amount != 0 and day > start.date:
                cash_flows.append((day, -amount))
        end_value = float(end.metrics.value)
        if end_value > 0:
            cash_flows.append((end.date, end_value))
        if len(cash_flows) < 2:
            return None
        has_positive = any(amount > 0 for _, amount in cash_flows)
        has_negative = any(amount < 0 for _, amount in cash_flows)
        if not has_positive or not has_negative:
            return None

        origin = cash_flows[0][0]

        def npv(rate: float) -> Optional[float]:
            if rate <= -0.999999999:
                return None
            base = 1.0 + rate
            total = 0.0
            for day, amount in cash_flows:
                years = (day - origin).days / 365.25
                total += amount / base**years
            return total if math.isfinite(total) else None

        low = -0.999999
        high = 10.0
        npv_low = npv(low)
        if npv_low is None:
            return None
        npv_high = npv(high)
        expanded = 0
        while npv_high is not None and npv_low * npv_high > 0 and expanded < 16:
            high *= 2.0
            npv_high = npv(high)
            expanded += 1
        if npv_high is None or npv_low * npv_high > 0:
            return None

        for _ in range(128):
            mid = (low + high) / 2.0
            npv_mid = npv(mid)
            if npv_mid is None:
                return None
            if abs(npv_mid) < 1e-7 or abs(high - low) < 1e-10:
                return Dezimal(str(round(mid, 10)))
            if npv_low * npv_mid > 0:
                low = mid
                npv_low = npv_mid
            else:
                high = mid
        return None

    @staticmethod
    def _hybrid_quality(
        provenance: set[GainsFlowProvenance],
    ) -> tuple[GainsQuality, list[GainsWarning]]:
        if GainsFlowProvenance.UNKNOWN in provenance:
            return GainsQuality.DEGRADED, [GainsWarning.UNRECONCILED_FLOWS]
        warnings: list[GainsWarning] = []
        if GainsFlowProvenance.REPLAYED_POSITIONS in provenance:
            warnings.append(GainsWarning.REPLAYED_POSITIONS)
        if provenance & {
            GainsFlowProvenance.QUANTITY_RESIDUAL,
            GainsFlowProvenance.NET_CONTRIBUTION_FALLBACK,
        }:
            warnings.append(GainsWarning.INFERRED_FLOWS)
        if warnings:
            return GainsQuality.ESTIMATED, warnings
        return GainsQuality.COMPLETE, []

    def _calculate_snapshots(
        self,
        query: GainsTimelineQuery,
        snapshots: list[AssetSnapshot],
        rates,
        historic: _HistoricRates,
        yesterday: date,
    ) -> GainsTimeline:
        snapshots = [
            snapshot for snapshot in snapshots if snapshot.moment.date() <= yesterday
        ]
        if not snapshots:
            return self._empty(query)

        snapshots_by_day: dict[date, list[AssetSnapshot]] = defaultdict(list)
        for snapshot in snapshots:
            snapshots_by_day[snapshot.moment.date()].append(snapshot)
        days = set(snapshots_by_day)
        days.update(self._commodity_days(snapshots, query.assets, historic, yesterday))
        days.update(self._fx_days(snapshots, query, rates.historic, yesterday))
        if days:
            day = min(days)
            day_end = max(days)
            while day <= day_end:
                days.add(day)
                day += timedelta(days=1)
        output_days = sorted(days)
        if not output_days:
            return self._empty(query)

        current: dict[str, dict[_AssetIdentity, AssetValuation]] = {}
        deleted_at: dict[str, date] = {}
        points: list[GainsTimelinePoint] = []
        last_known_basis = False
        last_missing_basis = False
        last_has_value = False

        for day in output_days:
            for snapshot in sorted(
                snapshots_by_day.get(day, []), key=lambda snapshot: snapshot.moment
            ):
                holder_assets: dict[_AssetIdentity, AssetValuation] = {}
                for valuation in snapshot.valuations:
                    if not self._matches(
                        valuation.product_type,
                        valuation.asset_key,
                        query.assets,
                        valuation.portfolio_name,
                        valuation.equity_type,
                        valuation.wallet_id,
                    ):
                        continue
                    identity = self._valuation_identity(snapshot.holder, valuation)
                    holder_assets[identity] = valuation
                current[snapshot.holder] = holder_assets
                if snapshot.holder_deleted_at is not None:
                    deleted_at[snapshot.holder] = snapshot.holder_deleted_at

            for holder, holder_deleted_at in deleted_at.items():
                if day >= holder_deleted_at and current.get(holder):
                    current[holder] = {}

            current_assets = self._flatten(current)
            current_values: dict[_AssetIdentity, Dezimal] = {}
            for identity, valuation in current_assets.items():
                value = self._valuation_value(
                    identity,
                    valuation,
                    day,
                    query.accrue_fixed_income,
                    query.base_currency,
                    rates,
                    {},
                    {},
                    historic,
                )
                if value is not None:
                    current_values[identity] = value

            current_costs: dict[_AssetIdentity, Dezimal] = {}
            covered_values: dict[_AssetIdentity, Dezimal] = {}
            covered_costs: dict[_AssetIdentity, Dezimal] = {}
            day_known_basis = False
            day_missing_basis = False
            for identity, value in current_values.items():
                valuation = current_assets[identity]
                cost = (
                    self._converted_cost(valuation, query.base_currency, rates, day)
                    if valuation.cost_basis is not None
                    else None
                )
                if cost is None:
                    day_missing_basis = True
                    continue
                day_known_basis = True
                current_costs[identity] = cost
                covered_values[identity] = value
                covered_costs[identity] = cost

            last_known_basis = day_known_basis
            last_missing_basis = day_missing_basis
            last_has_value = bool(current_values)

            bucket_values = self._sum_by_type(current_values)
            bucket_costs = self._sum_by_type(current_costs)
            bucket_covered_values = self._sum_by_type(covered_values)
            bucket_covered_costs = self._sum_by_type(covered_costs)
            product_types = set(bucket_values) | set(bucket_costs)
            breakdown: dict[str, GainsMetrics] = {}
            for product_type in sorted(product_types, key=lambda item: item.value):
                breakdown[product_type.value] = self._snapshot_metrics(
                    bucket_values.get(product_type, Dezimal(0)),
                    bucket_costs.get(product_type, Dezimal(0)),
                    bucket_covered_values.get(product_type),
                    bucket_covered_costs.get(product_type),
                )

            total_value = sum_of(bucket_values.values())
            total_cost = sum_of(bucket_costs.values())
            points.append(
                GainsTimelinePoint(
                    date=day,
                    metrics=self._snapshot_metrics(
                        total_value,
                        total_cost,
                        (
                            sum(bucket_covered_values.values(), Dezimal(0))
                            if day_known_basis
                            else None
                        ),
                        (
                            sum(bucket_covered_costs.values(), Dezimal(0))
                            if day_known_basis
                            else None
                        ),
                    ),
                    breakdown=breakdown,
                )
            )

        if not last_has_value:
            basis_status = GainsBasisStatus.NOT_APPLICABLE
        elif not last_known_basis:
            basis_status = GainsBasisStatus.UNKNOWN
        elif last_missing_basis:
            basis_status = GainsBasisStatus.PARTIAL_UNKNOWN
        else:
            basis_status = GainsBasisStatus.COMPLETE

        warnings: list[GainsWarning] = []
        not_applicable_reasons: list[GainsNotApplicableReason] = []
        if basis_status == GainsBasisStatus.PARTIAL_UNKNOWN:
            warnings.append(GainsWarning.PARTIAL_COST_BASIS)
        elif basis_status == GainsBasisStatus.UNKNOWN:
            not_applicable_reasons.append(GainsNotApplicableReason.NO_COST_BASIS)

        return GainsTimeline(
            currency=query.base_currency,
            points=points,
            method=GainsMethod.SNAPSHOT_BOOK_BASIS,
            basis=GainsBasis.BOOK_BASIS,
            quality=(
                GainsQuality.COMPLETE
                if basis_status == GainsBasisStatus.COMPLETE
                else GainsQuality.DEGRADED
            ),
            basis_status=basis_status,
            warnings=warnings,
            not_applicable_reasons=not_applicable_reasons,
        )

    @staticmethod
    def _snapshot_metrics(
        value: Dezimal,
        cost_basis: Dezimal,
        covered_value: Optional[Dezimal],
        covered_cost: Optional[Dezimal],
    ) -> GainsMetrics:
        gain = (
            covered_value - covered_cost
            if covered_value is not None and covered_cost is not None
            else None
        )
        return GainsMetrics(
            value=value,
            cost_basis=cost_basis,
            net_contributions=cost_basis,
            gain=gain,
            period_return=None,
            index=None,
        )

    def _fixed_income_days(
        self,
        snapshots: list[AssetSnapshot],
        assets: list[GainsAssetFilter],
        upper: date,
    ) -> set[date]:
        by_holder: dict[str, list[AssetSnapshot]] = defaultdict(list)
        for snapshot in snapshots:
            by_holder[snapshot.holder].append(snapshot)

        days: set[date] = set()
        for holder_snapshots in by_holder.values():
            holder_snapshots.sort(key=lambda snapshot: snapshot.moment)
            for index, snapshot in enumerate(holder_snapshots):
                if not any(
                    valuation.product_type in _FIXED_INCOME_TYPES
                    and self._matches(
                        valuation.product_type,
                        valuation.asset_key,
                        assets,
                        valuation.portfolio_name,
                        valuation.equity_type,
                        valuation.wallet_id,
                    )
                    for valuation in snapshot.valuations
                ):
                    continue
                start = snapshot.moment.date()
                next_snapshot = (
                    holder_snapshots[index + 1].moment.date()
                    if index + 1 < len(holder_snapshots)
                    else upper + timedelta(days=1)
                )
                end = min(upper, next_snapshot - timedelta(days=1))
                if snapshot.holder_deleted_at is not None:
                    end = min(end, snapshot.holder_deleted_at - timedelta(days=1))
                while start <= end:
                    days.add(start)
                    start += timedelta(days=1)
        return days

    def _commodity_days(
        self,
        snapshots: list[AssetSnapshot],
        assets: list[GainsAssetFilter],
        historic: _HistoricRates,
        yesterday: date,
    ) -> set[date]:
        """The trading days on which a snapshot saved before the cutoff is
        held, which it is until the holder saves again."""
        windows: dict[CommodityType, list[tuple[date, date]]] = defaultdict(list)
        by_holder: dict[str, list[AssetSnapshot]] = defaultdict(list)
        for snapshot in snapshots:
            by_holder[snapshot.holder].append(snapshot)
        for holder_snapshots in by_holder.values():
            holder_snapshots.sort(key=lambda snapshot: snapshot.moment)
            for index, snapshot in enumerate(holder_snapshots):
                snapshot_day = snapshot.moment.date()
                if snapshot_day >= COMMODITY_HISTORIC_CUTOFF:
                    continue
                end = yesterday
                if index + 1 < len(holder_snapshots):
                    end = min(
                        end,
                        holder_snapshots[index + 1].moment.date() - timedelta(days=1),
                    )
                if snapshot.holder_deleted_at is not None:
                    end = min(end, snapshot.holder_deleted_at - timedelta(days=1))
                for valuation in snapshot.valuations:
                    if (
                        self._is_historically_revaluable(valuation)
                        and self._matches(
                            valuation.product_type,
                            valuation.asset_key,
                            assets,
                            valuation.portfolio_name,
                            valuation.equity_type,
                            valuation.wallet_id,
                        )
                        and historic.get(valuation.commodity_type) is not None
                    ):
                        windows[valuation.commodity_type].append((snapshot_day, end))

        days: set[date] = set()
        for commodity_type, spans in windows.items():
            spans.sort()
            merged: list[list[date]] = []
            for start, end in spans:
                if merged and start <= merged[-1][1] + timedelta(days=1):
                    merged[-1][1] = max(merged[-1][1], end)
                else:
                    merged.append([start, end])
            for start, end in merged:
                days.update(
                    day for day in historic[commodity_type].days if start <= day <= end
                )
        return days

    @staticmethod
    def _is_historically_revaluable(valuation: AssetValuation) -> bool:
        return (
            valuation.product_type == ProductType.COMMODITY
            and valuation.commodity_type is not None
            and valuation.weight is not None
            and valuation.weight_unit is not None
        )

    def _inferred_flow(
        self,
        identity: _AssetIdentity,
        previous: Optional[AssetValuation],
        current: Optional[AssetValuation],
        previous_values_by_asset: dict[_AssetIdentity, Dezimal],
        prior_values_by_asset: dict[_AssetIdentity, Dezimal],
        flows: list[GainsFlow],
        has_settlement: bool,
        target_currency: str,
        rates,
        previous_day: Optional[date] = None,
        current_day: Optional[date] = None,
    ) -> tuple[Optional[Dezimal], Optional[GainsFlowProvenance]]:
        if previous is None and current is None:
            return None, None

        previous_value = prior_values_by_asset.get(identity, Dezimal(0))
        current_value = previous_values_by_asset.get(identity, Dezimal(0))
        has_transaction_cash = any(
            self._transaction_cash(flow) not in (None, Dezimal(0)) for flow in flows
        )

        if current is None:
            if has_transaction_cash or has_settlement:
                return None, None
            return -previous_value, GainsFlowProvenance.UNKNOWN

        if previous is None:
            return self._opening_flow(
                current,
                current_value,
                flows,
                target_currency,
                rates,
                current_day,
            )

        if previous.quantity is not None and current.quantity is not None:
            expected_quantity = previous.quantity
            has_unquantified_trade = False
            split_ratios = {
                split_day: ratio
                for split_day, ratio in self._splits_by_key.get(
                    (identity[1], identity[2]), {}
                ).items()
                if previous_day is not None
                and current_day is not None
                and previous_day < split_day <= current_day
            }
            split_flows_by_day: dict[date, list[GainsFlow]] = defaultdict(list)
            quantity_flows_by_day: dict[date, list[GainsFlow]] = defaultdict(list)
            for flow in flows:
                flow_day = flow.moment.date()
                if (
                    previous_day is not None
                    and flow_day < previous_day
                    and flow.transaction_type == TxType.SPLIT
                ):
                    continue
                if current_day is not None and flow_day > current_day:
                    continue
                if flow.transaction_type == TxType.SPLIT:
                    if flow.split_ratio is None:
                        if flow_day not in split_ratios:
                            has_unquantified_trade = True
                    elif not recorded_split(flow_day, flow.split_ratio, split_ratios):
                        split_ratios[flow_day] = flow.split_ratio
                    split_flows_by_day[flow_day].append(flow)
                elif flow.transaction_type in _POSITION_CHANGING_TYPES:
                    quantity_flows_by_day[flow_day].append(flow)

            event_days = (
                set(split_ratios) | set(split_flows_by_day) | set(quantity_flows_by_day)
            )
            for event_day in sorted(event_days):
                split_ratio = split_ratios.get(event_day)
                if split_ratio is not None:
                    expected_quantity *= split_ratio
                for flow in split_flows_by_day.get(event_day, []):
                    if flow.amount <= 0:
                        continue
                    if flow.price is None or flow.price <= 0:
                        has_unquantified_trade = True
                    else:
                        expected_quantity -= flow.amount / flow.price
                for flow in quantity_flows_by_day.get(event_day, []):
                    if flow.quantity is None:
                        has_unquantified_trade = True
                    else:
                        quantity = flow.quantity
                        if previous_day is not None and event_day < previous_day:
                            quantity *= self._split_factor(
                                identity[1], identity[2], event_day
                            )
                            quantity /= self._split_factor(
                                identity[1], identity[2], previous_day
                            )
                        if flow.transaction_type in _INFLOW_TYPES:
                            expected_quantity += quantity
                        else:
                            expected_quantity -= quantity
            if has_unquantified_trade:
                return None, None
            residual_quantity = current.quantity - expected_quantity
            if residual_quantity == 0:
                return None, None
            unit_value = self._unit_value(
                current.quantity,
                current_value,
                previous.quantity,
                previous_value,
            )
            if unit_value is None:
                return None, None
            inferred = residual_quantity * unit_value
            # a restated share count must not withdraw more than the position held
            if inferred >= 0 or -inferred <= previous_value:
                return inferred, GainsFlowProvenance.QUANTITY_RESIDUAL

        if has_transaction_cash:
            return None, None
        if previous.cost_basis is not None and current.cost_basis is not None:
            previous_cost = self._converted_cost(
                previous, target_currency, rates, current_day
            )
            current_cost = self._converted_cost(
                current, target_currency, rates, current_day
            )
            if previous_cost is not None and current_cost is not None:
                return (
                    current_cost - previous_cost,
                    GainsFlowProvenance.NET_CONTRIBUTION_FALLBACK,
                )
        return None, None

    def _replay_windows(
        self,
        flows: list[GainsFlow],
        snapshots: list[AssetSnapshot],
        query: GainsTimelineQuery,
        yesterday: date,
        range_from: Optional[date] = None,
        collect_days: bool = True,
        dated_flow_ids: Optional[set[int]] = None,
    ) -> tuple[dict[_AssetIdentity, tuple[date, date, date]], set[date]]:
        latest_pre_range: dict[tuple[str, ProductType, str, str, str], date] = {}
        covering_snapshot_day: dict[tuple[str, ProductType, str, str, str], date] = {}
        covering_identity: dict[
            tuple[str, ProductType, str, str, str], _AssetIdentity
        ] = {}
        upper = min(query.to_date or yesterday, yesterday)
        latest_holder_day: dict[str, date] = {}
        for snapshot in snapshots:
            snapshot_day = snapshot.moment.date()
            if upper >= snapshot_day > latest_holder_day.get(snapshot.holder, date.min):
                latest_holder_day[snapshot.holder] = snapshot_day
            for valuation in snapshot.valuations:
                if not self._matches(
                    valuation.product_type,
                    valuation.asset_key,
                    query.assets,
                    valuation.portfolio_name,
                    valuation.equity_type,
                    valuation.wallet_id,
                ):
                    continue
                identity = GetGainsTimelineImpl._valuation_identity(
                    snapshot.holder, valuation
                )
                key = GetGainsTimelineImpl._identity_key(identity)
                if range_from is not None and snapshot_day < range_from:
                    if snapshot_day > latest_pre_range.get(key, date.min):
                        latest_pre_range[key] = snapshot_day
                elif snapshot_day < covering_snapshot_day.get(key, date.max):
                    covering_snapshot_day[key] = snapshot_day
                    covering_identity[key] = identity

        bounds: dict[tuple[str, ProductType, str, str, str], list[date]] = {}
        flow_days: dict[tuple[str, ProductType, str, str, str], set[date]] = (
            defaultdict(set)
        )
        identities_by_key: dict[
            tuple[str, ProductType, str, str, str], _AssetIdentity
        ] = {}
        outflow_keys: set[tuple[str, ProductType, str, str, str]] = set()
        for flow in flows:
            if (
                flow.product_type not in _REPLAY_PRODUCT_TYPES
                or flow.transaction_type not in _POSITION_CHANGING_TYPES
                or (dated_flow_ids is not None and id(flow) in dated_flow_ids)
                or not self._matches(
                    flow.product_type,
                    flow.asset_key,
                    query.assets,
                    flow.portfolio_name,
                    flow.equity_type,
                    flow.wallet_id,
                    flow.related_portfolios,
                )
            ):
                continue
            identity = GetGainsTimelineImpl._flow_identity(flow)
            key = GetGainsTimelineImpl._identity_key(identity)
            flow_day = flow.moment.date()
            if (
                flow.transaction_type not in _INFLOW_TYPES
                and flow_day > latest_pre_range.get(key, date.max)
            ):
                outflow_keys.add(key)
            entry = bounds.setdefault(key, [flow_day, flow_day])
            entry[0] = min(entry[0], flow_day)
            entry[1] = max(entry[1], flow_day)
            flow_days[key].add(flow_day)
            existing = identities_by_key.get(key)
            if existing is None or (not existing[4] and identity[4]):
                identities_by_key[key] = identity

        for flow in flows:
            if (
                flow.transaction_type != TxType.SPLIT
                or flow.amount <= 0
                or flow.product_type not in _REPLAY_PRODUCT_TYPES
                or not self._matches(
                    flow.product_type,
                    flow.asset_key,
                    query.assets,
                    flow.portfolio_name,
                    flow.equity_type,
                    flow.wallet_id,
                    flow.related_portfolios,
                )
            ):
                continue
            key = GetGainsTimelineImpl._identity_key(
                GetGainsTimelineImpl._flow_identity(flow)
            )
            entry = bounds.get(key)
            flow_day = flow.moment.date()
            if entry is None or flow_day < entry[0]:
                continue
            entry[1] = max(entry[1], flow_day)
            flow_days[key].add(flow_day)

        windows: dict[_AssetIdentity, tuple[date, date, date]] = {}
        days: set[date] = set()
        for key, (first_day, last_day) in bounds.items():
            replay_from = latest_pre_range.get(key)
            eligible = [
                day
                for day in flow_days[key]
                if replay_from is None or day > replay_from
            ]
            if not eligible:
                continue
            covering = covering_snapshot_day.get(key)
            if replay_from is not None and (
                covering is not None
                or key in outflow_keys
                or (
                    min(eligible) < range_from
                    and latest_holder_day.get(key[0], date.min)
                    >= max(day for day in eligible if day < range_from)
                )
            ):
                # held before the range: a later snapshot shows its legs, so they
                # wait for it as in the full series. Only buys a stale snapshot
                # will never show are replayed on it
                continue
            first = min(eligible)
            last = max(eligible)
            if covering is not None and covering <= first:
                continue
            end = min(last, covering - timedelta(days=1)) if covering else last
            if first > end:
                continue
            if (
                range_from is not None
                and last < range_from
                and self._net_quantity_is_zero(
                    flow
                    for flow in flows
                    if GetGainsTimelineImpl._identity_key(
                        GetGainsTimelineImpl._flow_identity(flow)
                    )
                    == key
                )
            ):
                continue
            window_identity = covering_identity.get(key, identities_by_key[key])
            tail_end = (covering - timedelta(days=1)) if covering else yesterday
            windows[window_identity] = (first, end, tail_end)
            if collect_days:
                days.update(day for day in eligible if first <= day <= end)
        if collect_days:
            until = date.min
            for first, _, tail_end in sorted(windows.values()):
                days.update(days_between(max(first, until), tail_end))
                until = max(until, tail_end)
        return windows, days

    def _seed_pending_flows(
        self,
        query: GainsTimelineQuery,
        range_from: date,
        snapshots: list[AssetSnapshot],
        flows: list[GainsFlow],
        fixed_income_backfill: dict[_AssetIdentity, _FixedIncomeBackfill],
        replay_identity_by_key: dict[
            tuple[str, ProductType, str, str, str], _AssetIdentity
        ],
        internal_transfer_flow_ids: set[int],
        snapshots_by_day: dict[date, list[AssetSnapshot]],
        pending_market_flows: dict[_AssetIdentity, list[GainsFlow]],
        pending_market_anchors: dict[_AssetIdentity, Optional[Dezimal]],
        pending_fixed_income_flows: dict[_AssetIdentity, list[GainsFlow]],
        rates,
        dated_holdings: _DatedHoldings,
    ) -> set[_AssetIdentity]:
        """Trades and payouts dated before the range that no snapshot before it
        reflects yet are still waiting when it opens, exactly as the full series
        would have them: the pre-range snapshots are replayed against them.

        Only legs dated after a holder's first loaded snapshot can be anchored;
        older ones are taken as already reflected. Returns the fixed income
        assets those snapshots showed."""
        pre_range: dict[str, list[AssetSnapshot]] = defaultdict(list)
        for snapshot in snapshots:
            if snapshot.moment.date() < range_from:
                pre_range[snapshot.holder].append(snapshot)
        first_days = {
            holder: min(snapshot.moment.date() for snapshot in holder_snapshots)
            for holder, holder_snapshots in pre_range.items()
        }
        legs: list[GainsFlow] = []
        for flow in flows:
            flow_day = flow.moment.date()
            if flow_day >= range_from:
                break
            first_day = first_days.get(flow.holder)
            if (
                first_day is None
                or flow_day <= first_day
                or id(flow) in internal_transfer_flow_ids
            ):
                continue
            if flow.product_type in _FIXED_INCOME_TYPES:
                legs.append(flow)
                continue
            if (
                flow.transaction_type not in HOLDING_TRADE_TX_TYPES
                or flow.quantity is None
                or self._identity_key(self._flow_identity(flow))
                in replay_identity_by_key
            ):
                continue
            legs.append(flow)
        if not legs:
            return set()

        events: dict[date, tuple[list[AssetSnapshot], list[GainsFlow]]] = defaultdict(
            lambda: ([], [])
        )
        upcoming: dict[date, list[AssetSnapshot]] = defaultdict(list)
        for day, day_snapshots in snapshots_by_day.items():
            upcoming[day].extend(day_snapshots)
        for holder in {flow.holder for flow in legs}:
            for snapshot in pre_range[holder]:
                events[snapshot.moment.date()][0].append(snapshot)
                upcoming[snapshot.moment.date()].append(snapshot)
        for flow in legs:
            events[flow.moment.date()][1].append(flow)
        for day in dated_holdings.by_day:
            if day < range_from:
                # a defaultdict: naming the day is enough to go through it
                events[day]

        holdings: dict[str, dict[_AssetIdentity, AssetValuation]] = {}
        last_days: dict[_AssetIdentity, date] = {}
        previous_assets: dict[_AssetIdentity, AssetValuation] = {}
        observed_fixed_income: set[_AssetIdentity] = set()
        # what the legs booked before the range belongs to the time before it
        period_flows: dict[_AssetIdentity, Dezimal] = defaultdict(lambda: Dezimal(0))
        contributions: dict[_AssetIdentity, Dezimal] = defaultdict(lambda: Dezimal(0))
        unreconciled: dict[_AssetIdentity, list[GainsFlow]] = defaultdict(list)
        provenance: set[GainsFlowProvenance] = set()
        for day in sorted(events):
            day_snapshots, day_flows = events[day]
            changed_holders: set[str] = set()
            observed_today: dict[_AssetIdentity, date] = {}
            for snapshot in sorted(day_snapshots, key=lambda item: item.moment):
                holder_assets: dict[_AssetIdentity, AssetValuation] = {}
                for valuation in snapshot.valuations:
                    if not self._matches(
                        valuation.product_type,
                        valuation.asset_key,
                        query.assets,
                        valuation.portfolio_name,
                        valuation.equity_type,
                        valuation.wallet_id,
                    ):
                        continue
                    identity = self._valuation_identity(snapshot.holder, valuation)
                    holder_assets[identity] = valuation
                    observed_today[identity] = day
                holdings[snapshot.holder] = holder_assets
                changed_holders.add(snapshot.holder)
            dated_today = {
                identity: valuation
                for identity, valuation in dated_holdings.by_day.get(day, {}).items()
                if identity[0] in holdings
            }
            for identity, valuation in dated_today.items():
                self._hold(holdings, identity, valuation)
                observed_today[identity] = day
            current_assets = self._flatten(holdings)
            self._apply_fixed_income_backfill(
                current_assets, fixed_income_backfill, day
            )
            for flow in day_flows:
                identity = self._flow_identity(flow)
                if flow.product_type in _FIXED_INCOME_TYPES:
                    pending_fixed_income_flows[identity].append(flow)
                else:
                    self._defer_market_flow(
                        pending_market_flows,
                        pending_market_anchors,
                        identity,
                        flow,
                        previous_assets,
                        last_days.get(identity, day),
                    )
            changed = {
                identity
                for identity in (*previous_assets, *current_assets)
                if identity[0] in changed_holders
            }
            changed.update(dated_today)
            self._record_observed_market_flows(
                pending_market_flows,
                pending_market_anchors,
                day,
                changed,
                previous_assets,
                current_assets,
                period_flows,
                contributions,
                unreconciled,
                query.base_currency,
                rates,
                query.accrue_fixed_income,
                provenance,
                upcoming_snapshots=upcoming,
            )
            observed_fixed_income.update(
                identity
                for identity, valuation in current_assets.items()
                if valuation.product_type in _FIXED_INCOME_TYPES
            )
            self._record_ready_fixed_income_flows(
                pending_fixed_income_flows,
                current_assets,
                period_flows,
                contributions,
                unreconciled,
                previous_assets,
                observed_fixed_income,
                query.base_currency,
                rates,
                query.accrue_fixed_income,
                provenance,
                day,
            )
            last_days.update(observed_today)
            previous_assets = current_assets
        return observed_fixed_income

    @staticmethod
    def _hold(
        current: dict[str, dict[_AssetIdentity, AssetValuation]],
        identity: _AssetIdentity,
        valuation: Optional[AssetValuation],
    ) -> None:
        held = current.setdefault(identity[0], {})
        if valuation is None:
            held.pop(identity, None)
        else:
            held[identity] = valuation

    def _date_trades_between_saves(
        self,
        query: GainsTimelineQuery,
        snapshots: list[AssetSnapshot],
        flows: list[GainsFlow],
        rates: CurrencyConverter,
    ) -> _DatedHoldings:
        """Trades whose units explain how a holding changed from one save to the
        next are shown on the day they were made. The others wait for a save to
        show them, as some trade may be missing or still settling."""
        dated = _DatedHoldings()
        legs_by_holder: dict[str, dict[_AssetIdentity, list[GainsFlow]]] = defaultdict(
            dict
        )
        for flow in flows:
            if (
                flow.product_type in _REPLAY_PRODUCT_TYPES
                and (
                    flow.transaction_type in _POSITION_CHANGING_TYPES
                    or flow.transaction_type == TxType.SPLIT
                )
                and self._matches(
                    flow.product_type,
                    flow.asset_key,
                    query.assets,
                    flow.portfolio_name,
                    flow.equity_type,
                    flow.wallet_id,
                    flow.related_portfolios,
                )
            ):
                legs_by_holder[flow.holder].setdefault(
                    self._flow_identity(flow), []
                ).append(flow)
        saves_by_holder: dict[str, dict[date, AssetSnapshot]] = defaultdict(dict)
        for snapshot in sorted(snapshots, key=lambda snapshot: snapshot.moment):
            if snapshot.holder in legs_by_holder:
                saves_by_holder[snapshot.holder][snapshot.moment.date()] = snapshot

        for holder, saves in saves_by_holder.items():
            traded = legs_by_holder[holder]
            leg_days: dict[_AssetIdentity, list[date]] = {}
            for identity, legs in traded.items():
                legs.sort(key=lambda flow: flow.moment)
                leg_days[identity] = [flow.moment.date() for flow in legs]
            held = [
                (
                    day,
                    {
                        identity: valuation
                        for valuation in snapshot.valuations
                        if (identity := self._valuation_identity(holder, valuation))
                        in traded
                    },
                )
                for day, snapshot in saves.items()
            ]
            seen: set[tuple[str, ProductType, str, str, str]] = set()
            for (day, before), (next_day, after) in zip(held, held[1:]):
                shown = {self._identity_key(identity) for identity in before}
                seen |= shown
                if (next_day - day).days < 2:
                    continue
                # one bought again after a save without it. Until a save shows a
                # holding for the first time, its trades are replayed instead
                again = [
                    identity
                    for identity in after
                    if (key := self._identity_key(identity)) in seen
                    and key not in shown
                ]
                for identity in (*before, *again):
                    days = leg_days[identity]
                    # trades around a save may still be missing from it
                    first = bisect_left(days, day - timedelta(days=_INFLOW_SETTLE_DAYS))
                    if first == bisect_left(days, next_day):
                        continue
                    self._date_trades(
                        dated,
                        identity,
                        before.get(identity),
                        after.get(identity),
                        traded[identity][first : bisect_right(days, next_day)],
                        day,
                        next_day,
                        rates,
                    )
        return dated

    def _date_trades(
        self,
        dated: _DatedHoldings,
        identity: _AssetIdentity,
        before: Optional[AssetValuation],
        after: Optional[AssetValuation],
        legs: list[GainsFlow],
        day: date,
        next_day: date,
        rates: CurrencyConverter,
    ) -> None:
        held = before.quantity if before is not None else Dezimal(0)
        left = after.quantity if after is not None else Dezimal(0)
        if held is None or left is None:
            return
        late = sum(flow.moment.date() <= day for flow in legs)
        for index in range(late - 1, -1, -1):
            if id(legs[index]) in dated.flow_ids or not self._is_unit_trade(
                legs[index]
            ):
                legs = legs[index + 1 :]
                late -= index + 1
                break
        if (
            not legs
            or not all(self._is_unit_trade(flow) for flow in legs)
            or any(
                min(day, legs[0].moment.date()) <= split_day <= next_day
                for split_day in self._splits_by_key.get(identity[1:3], ())
            )
        ):
            return
        quantities = [self._signed_flow_quantity(flow) for flow in legs]
        told = dated_legs(quantities, late, left - held)
        dust = quantity_dust(identity[1])
        running = held
        for quantity in quantities[told]:
            running += quantity
            if running < -dust:
                return
        unit_values = [
            valuation.market_value / valuation.quantity
            for valuation in (before, after)
            if valuation is not None
            and valuation.quantity is not None
            and valuation.quantity > 0
        ]
        holding = before
        if holding is None:
            holding = replace(
                after,
                quantity=Dezimal(0),
                market_value=Dezimal(0),
                cost_basis=Dezimal(0) if after.cost_basis is not None else None,
            )
        for flow in legs[told]:
            behind = (day - flow.moment.date()).days
            if behind >= 0:
                # the save does not have it, so it counts from the day after
                flow.moment += timedelta(days=behind + 1)
            flow_day = flow.moment.date()
            if flow_day >= next_day:
                break
            holding = self._holding_after_trade(holding, flow, unit_values, rates)
            dated.flow_ids.add(id(flow))
            dated.by_day[flow_day][identity] = (
                holding if holding.quantity > dust else None
            )

    @staticmethod
    def _is_unit_trade(flow: GainsFlow) -> bool:
        return (
            flow.transaction_type in HOLDING_TRADE_TX_TYPES
            and flow.quantity is not None
            and flow.quantity > 0
        )

    def _holding_after_trade(
        self,
        holding: AssetValuation,
        flow: GainsFlow,
        unit_values: list[Dezimal],
        rates: CurrencyConverter,
    ) -> AssetValuation:
        quantity = holding.quantity
        value = holding.market_value
        cost = holding.cost_basis
        if flow.transaction_type in _INFLOW_TYPES:
            value += flow.amount
            quantity += flow.quantity
            if cost is not None:
                paid = self._convert(
                    self._transaction_cash(flow),
                    flow.currency,
                    self._cost_currency(holding),
                    rates,
                    flow.moment.date(),
                )
                cost = cost + paid if paid is not None else None
        else:
            kept = max(1 - flow.quantity / quantity, Dezimal(0))
            value *= kept
            quantity -= flow.quantity
            if cost is not None:
                cost *= kept
        price = self._traded_price(flow, unit_values)
        return replace(
            holding,
            quantity=quantity,
            market_value=quantity * price if price is not None else value,
            cost_basis=cost,
        )

    @staticmethod
    def _traded_price(flow: GainsFlow, unit_values: list[Dezimal]) -> Optional[Dezimal]:
        """What a trade tells its holding was worth per unit that day, or None
        when it is too far from what the saves around it say."""
        # its price goes first, as the amount of a small trade is rounded to
        # cents, but either may be wrong: some pay more than their units are worth
        prices = [
            price
            for price in (flow.price, flow.amount / flow.quantity)
            if price is not None and price > 0
        ]
        if not prices or not unit_values:
            return None
        lowest, highest = min(unit_values), max(unit_values)

        def times_away(price: Dezimal) -> Dezimal:
            return max(lowest / price, price / highest, Dezimal(1))

        price = min(prices, key=times_away)
        return price if times_away(price) <= _TRADE_PRICE_SPREAD else None

    def _unexplained_holding_flows(
        self,
        valuation: Optional[AssetValuation],
        value: Optional[Dezimal],
        position: Optional[_ReplayPosition],
        day: date,
        target_currency: str,
        rates,
        booked_quantity: Dezimal = Dezimal(0),
        booked_cost: Dezimal = Dezimal(0),
    ) -> Optional[tuple[Dezimal, Dezimal]]:
        """Returns the (return flow, contribution) for the units a hand-entered
        holding or an exchange's coin has beyond its replayed trades when it is
        first snapshotted, or that it lacks.

        They enter the return at market value so the handover does not move it,
        while what they cost is what counts as contributed.
        """
        if (
            valuation is None
            or value is None
            or position is None
            or position.quantity is None
            or valuation.quantity is None
        ):
            return None
        held = valuation.quantity * self._split_factor(
            valuation.product_type, valuation.asset_key, day
        )
        if held <= 0:
            return None
        unexplained = held - position.quantity - booked_quantity
        if unexplained == 0:
            return Dezimal(0), Dezimal(0)
        flow = value * unexplained / held
        contribution = flow
        if valuation.cost_basis is not None:
            stored_cost = self._converted_cost(valuation, target_currency, rates, day)
            replayed_cost = self._convert(
                position.book_value + booked_cost,
                valuation.currency,
                target_currency,
                rates,
                day,
            )
            if stored_cost is not None and replayed_cost is not None:
                contribution = stored_cost - replayed_cost
        return flow, contribution

    def _unexplained_opening_cost(
        self,
        valuation: Optional[AssetValuation],
        flows: list[GainsFlow],
        target_currency: str,
        rates,
        day: date,
    ) -> Optional[Dezimal]:
        """What a hand-entered holding says the shares its first trades do not
        explain cost: its stored cost less what those trades cost."""
        if valuation is None or valuation.cost_basis is None:
            return None
        stored_cost = self._converted_cost(valuation, target_currency, rates, day)
        if stored_cost is None:
            return None
        booked = Dezimal(0)
        for flow in flows:
            if flow.transaction_type not in _POSITION_CHANGING_TYPES:
                continue
            cash = (self._transaction_cash(flow) or Dezimal(0)) + self._fee_cost(flow)
            converted = self._convert(
                cash, flow.currency, target_currency, rates, flow.moment.date()
            )
            if converted is None:
                return None
            booked += converted
        return stored_cost - booked

    def _fixed_income_backfill(
        self,
        snapshots: list[AssetSnapshot],
        flows: list[GainsFlow],
        holders: set[str],
        query: GainsTimelineQuery,
    ) -> dict[_AssetIdentity, _FixedIncomeBackfill]:
        if not holders:
            return {}
        first_seen: dict[
            tuple[str, ProductType, str, str, str],
            tuple[date, _AssetIdentity, AssetValuation],
        ] = {}
        for snapshot in sorted(snapshots, key=lambda item: item.moment):
            if snapshot.holder not in holders:
                continue
            for valuation in snapshot.valuations:
                if valuation.product_type not in _FIXED_INCOME_TYPES or not (
                    self._matches(
                        valuation.product_type, valuation.asset_key, query.assets
                    )
                ):
                    continue
                identity = self._valuation_identity(snapshot.holder, valuation)
                first_seen.setdefault(
                    self._identity_key(identity),
                    (snapshot.moment.date(), identity, valuation),
                )
        if not first_seen:
            return {}
        principal_legs: dict[
            tuple[str, ProductType, str, str, str], list[tuple[date, Dezimal, bool]]
        ] = defaultdict(list)
        for flow in sorted(
            flows, key=lambda flow: (flow.moment.date(), flow.told_order or 0)
        ):
            if flow.product_type not in _FIXED_INCOME_TYPES or (
                flow.transaction_type != TxType.INVESTMENT
                and flow.transaction_type not in _PRINCIPAL_RETURN_TYPES
            ):
                continue
            is_investment = flow.transaction_type == TxType.INVESTMENT
            legs = principal_legs[self._identity_key(self._flow_identity(flow))]
            if is_investment:
                change = flow.amount
            elif flow.transaction_type == TxType.SELL:
                # a stake sold for more than it cost gives back its cost
                put_in = sum((leg_change for _, leg_change, _ in legs), Dezimal(0))
                change = -min(flow.amount, max(put_in, Dezimal(0)))
            else:
                change = -flow.amount
            legs.append((flow.moment.date(), change, is_investment))
        backfills: dict[_AssetIdentity, _FixedIncomeBackfill] = {}
        for key, (first_day, identity, valuation) in first_seen.items():
            legs = principal_legs.get(key, [])
            start = min(
                (
                    leg_day
                    for leg_day, _, is_investment in legs
                    if is_investment and leg_day < first_day
                ),
                default=None,
            )
            if start is None:
                continue
            backfills[identity] = _FixedIncomeBackfill(
                start=start,
                end=first_day - timedelta(days=1),
                valuation=valuation,
                principal_changes=tuple(
                    (leg_day, change)
                    for leg_day, change, _ in legs
                    if start <= leg_day <= first_day
                ),
            )
        return backfills

    @staticmethod
    def _apply_fixed_income_backfill(
        assets: dict[_AssetIdentity, AssetValuation],
        backfills: dict[_AssetIdentity, _FixedIncomeBackfill],
        day: date,
    ) -> set[_AssetIdentity]:
        applied: set[_AssetIdentity] = set()
        for identity, backfill in backfills.items():
            if identity in assets:
                continue
            valuation = backfill.valuation_at(day)
            if valuation is not None:
                assets[identity] = valuation
                applied.add(identity)
        return applied

    @staticmethod
    def _hand_kept_holders(snapshots: list[AssetSnapshot]) -> set[str]:
        return {
            snapshot.holder
            for snapshot in snapshots
            if snapshot.source in _RECONSTRUCTED_HOLDING_SOURCES
            or (
                snapshot.valuations
                and all(
                    valuation.product_type in _HAND_ENTERED_PRODUCT_TYPES
                    for valuation in snapshot.valuations
                )
            )
        }

    def _group_commodities(
        self, snapshots: list[AssetSnapshot], query: GainsTimelineQuery
    ) -> None:
        """Holds the hand-entered pieces the query selects as one holding per
        metal and currency in each save, and reads each group's saves.

        Pieces are only told apart to know when each was first and last saved,
        which is all a purchase date needs. A piece is followed by the key it
        was saved with; rows saved before keys existed stand for themselves by
        their row id and pair with the previous save only when that pairing is
        unique both ways. A piece not followed is only seen first later, which
        never adds weight nor money."""
        self._metal_groups = {}
        by_holder: dict[str, list[AssetSnapshot]] = defaultdict(list)
        for snapshot in snapshots:
            by_holder[snapshot.holder].append(snapshot)
        for holder, holder_snapshots in by_holder.items():
            holder_snapshots.sort(key=lambda snapshot: snapshot.moment)
            previous: list[tuple[str, str, AssetValuation]] = []
            by_day: dict[date, dict[tuple, dict[str, AssetValuation]]] = {}
            for position, snapshot in enumerate(holder_snapshots):
                pieces = [
                    valuation
                    for valuation in snapshot.valuations
                    if valuation.product_type == ProductType.COMMODITY
                    and valuation.commodity_type is not None
                    and valuation.quantity is not None
                    and self._matches(
                        valuation.product_type,
                        valuation.asset_key,
                        query.assets,
                        valuation.portfolio_name,
                        valuation.equity_type,
                        valuation.wallet_id,
                    )
                ]
                if not any(
                    valuation.product_type == ProductType.COMMODITY
                    for valuation in snapshot.valuations
                ):
                    by_day[snapshot.moment.date()] = {}
                    previous = []
                    continue
                matched = self._match_commodity_pieces(pieces, previous)
                current: list[tuple[str, str, AssetValuation]] = []
                groups: dict[tuple, dict[str, AssetValuation]] = defaultdict(dict)
                for offset, valuation in enumerate(pieces):
                    lineage = matched[offset] or f"{position}:{offset}"
                    current.append(
                        (lineage, self._piece_lineage(valuation, lineage), valuation)
                    )
                    groups[(valuation.commodity_type, valuation.currency)][lineage] = (
                        valuation
                    )
                previous = current
                by_day[snapshot.moment.date()] = groups
                saved_before_cutoff = snapshot.moment.date() < COMMODITY_HISTORIC_CUTOFF
                snapshot.valuations = [
                    valuation
                    for valuation in snapshot.valuations
                    if valuation.product_type != ProductType.COMMODITY
                ] + [
                    self._held_metal(
                        commodity_type, currency, members, saved_before_cutoff
                    )
                    for (commodity_type, currency), members in groups.items()
                ]

            days = sorted(by_day)
            holder_groups: dict[tuple, _MetalGroup] = {}
            # the metal and currency each piece was first saved in
            origin: dict[str, tuple] = {}
            for day in days:
                for key, members in by_day[day].items():
                    commodity_type, currency = key
                    held = self._held_metal(
                        commodity_type,
                        currency,
                        members,
                        day < COMMODITY_HISTORIC_CUTOFF,
                    )
                    identity = self._valuation_identity(holder, held)
                    group = holder_groups.get(key)
                    if group is None:
                        carried_key = (
                            f"{commodity_type.value}{_METAL_GROUP_SEPARATOR}"
                            f"{_CARRIED_METAL}"
                        )
                        group = _MetalGroup(
                            commodity_type=commodity_type,
                            currency=currency,
                            carried_identity=(
                                *identity[:2],
                                carried_key,
                                *identity[3:],
                            ),
                            # the holder's saves before the metal appeared
                            saves=[(earlier, {}) for earlier in days if earlier < day],
                        )
                        holder_groups[key] = group
                        self._metal_groups[identity] = group
                    group.held[day] = held
                    for lineage, valuation in members.items():
                        lot = valuation.lots[0] if valuation.lots else None
                        group.terms[lineage] = _LotTerms(
                            weight=self._ounces(valuation),
                            cost=valuation.cost_basis,
                            purchase_date=lot.purchase_date if lot else None,
                            continued=origin.setdefault(lineage, key) != key,
                        )
                for key, group in holder_groups.items():
                    members = by_day[day].get(key, {})
                    group.saves.append(
                        (
                            day,
                            {
                                lineage: (self._ounces(valuation), valuation.cost_basis)
                                for lineage, valuation in members.items()
                            },
                        )
                    )

    @staticmethod
    def _has_dated_commodity(snapshots: list[AssetSnapshot]) -> bool:
        return any(
            lot.purchase_date is not None
            for snapshot in snapshots
            for valuation in snapshot.valuations
            if valuation.product_type == ProductType.COMMODITY
            for lot in valuation.lots
        )

    @staticmethod
    def _ounces(valuation: AssetValuation) -> Dezimal:
        return valuation.quantity or Dezimal(0)

    @classmethod
    def _held_metal(
        cls,
        commodity_type: CommodityType,
        currency: str,
        members: dict[str, AssetValuation],
        saved_before_cutoff: bool,
    ) -> AssetValuation:
        pieces = list(members.values())
        weight = sum((cls._ounces(piece) for piece in pieces), Dezimal(0))
        costs = [piece.cost_basis for piece in pieces if piece.cost_basis is not None]
        return AssetValuation(
            product_type=ProductType.COMMODITY,
            asset_key=f"{commodity_type.value}{_METAL_GROUP_SEPARATOR}{_HELD_METAL}",
            currency=currency,
            market_value=sum((piece.market_value for piece in pieces), Dezimal(0)),
            quantity=weight,
            cost_basis=sum(costs, Dezimal(0)) if costs else None,
            commodity_type=commodity_type,
            weight=weight,
            weight_unit=WeightUnit.TROY_OUNCE,
            lots=tuple(lot for piece in pieces for lot in piece.lots),
            priced_from_history=saved_before_cutoff,
        )

    @staticmethod
    def _is_metal_group(identity: _AssetIdentity) -> bool:
        return (
            identity[1] == ProductType.COMMODITY
            and _METAL_GROUP_SEPARATOR in identity[2]
        )

    def _commodity_carry(
        self,
        historic: _HistoricRates,
        rates: CurrencyConverter,
    ) -> tuple[dict[_AssetIdentity, _MetalCarry], bool]:
        """Each metal group's schedule of carried-back purchases, and whether
        a dated piece could not be carried back for lack of metal prices."""
        carries: dict[_AssetIdentity, _MetalCarry] = {}
        missing = False
        for identity, group in self._metal_groups.items():
            first_seen: dict[str, date] = {}
            for day, weights in group.saves:
                for lineage in weights:
                    first_seen.setdefault(lineage, day)
            dated = {
                lineage
                for lineage, lot in group.terms.items()
                if lot.purchase_date is not None
                and lot.purchase_date < first_seen.get(lineage, date.max)
            }
            metal_rates = historic.get(group.commodity_type)
            if not metal_rates or not metal_rates.prices:
                metal_rates = None
            native = group.currency.upper()
            price_currency = native
            anchors: dict[date, tuple[Dezimal, Dezimal]] = {}
            terms = dict(group.terms)
            if metal_rates is not None:
                if native not in metal_rates.prices:
                    price_currency = (
                        FX_HISTORY_BASE
                        if FX_HISTORY_BASE in metal_rates.prices
                        else metal_rates.currencies[0]
                    )
                # A save before the cutoff is valued at its day's close, always
                # published. A later one holds a live price, so what is carried
                # back is scaled to the last close before it, which no longer
                # changes.
                for day, held in group.held.items():
                    weight = held.quantity or Dezimal(0)
                    if weight <= 0:
                        continue
                    anchor_day = (
                        day
                        if day < COMMODITY_HISTORIC_CUTOFF
                        else day - timedelta(days=1)
                    )
                    anchor_price = metal_rates.price_on(anchor_day, price_currency)
                    anchor_value = self._commodity_value(
                        held, day, price_currency, rates, historic
                    )
                    if anchor_price and anchor_value is not None and anchor_value > 0:
                        anchors[day] = (anchor_price, anchor_value / weight)
                for lineage in dated:
                    lot = terms[lineage]
                    start = (
                        lot.purchase_date
                        if metal_rates.price_on(lot.purchase_date, price_currency)
                        is not None
                        else metal_rates.first_priced_day(lot.purchase_date)
                    )
                    terms[lineage] = replace(lot, start=start)
                    if start is None or start >= first_seen[lineage]:
                        missing = True
                    elif any(
                        start < day <= first_seen[lineage] and day not in anchors
                        for day, held in group.held.items()
                        if held.quantity is not None and held.quantity > 0
                    ):
                        # a save it could be carried back from has no price
                        missing = True
            elif dated:
                missing = True
            schedule = schedule_commodity_lots(group.saves, terms, set(anchors))
            carries[identity] = _MetalCarry(
                identity=group.carried_identity,
                currency=group.currency,
                lots=schedule.carried,
                anchors=anchors,
                price_currency=price_currency,
                metal_rates=metal_rates,
                carried_into=schedule.carried_into,
                purchases=schedule.purchases,
                template=AssetValuation(
                    product_type=ProductType.COMMODITY,
                    asset_key=group.carried_identity[2],
                    currency=group.currency,
                    market_value=Dezimal(0),
                    commodity_type=group.commodity_type,
                ),
            )
        return carries, missing

    @staticmethod
    def _apply_commodity_carry(
        assets: dict[_AssetIdentity, AssetValuation],
        carries: dict[_AssetIdentity, _MetalCarry],
        day: date,
        rates: CurrencyConverter,
        through_slot: bool = False,
    ) -> None:
        """Adds each group's purchases carried back over ``day``, valued in its
        own currency. They carry no weight, so they are not revalued again."""
        for carry in carries.values():
            value = Dezimal(0)
            weight = Dezimal(0)
            cost: Optional[Dezimal] = Dezimal(0)
            held = False
            for lot in carry.lots:
                lot_value = carry.lot_value(lot, day, rates, through_slot)
                if lot_value is None:
                    continue
                held = True
                value += lot_value
                weight += lot.weight
                cost = (
                    cost + lot.cost
                    if cost is not None and lot.cost is not None
                    else None
                )
            if not held:
                continue
            # a copy of a prepared valuation: building one per day is most of
            # the cost of a long carry-back
            carried = copy(carry.template)
            carried.market_value = value
            carried.quantity = weight
            carried.cost_basis = cost
            assets[carry.identity] = carried

    def _record_metal_moves(
        self,
        day: date,
        carries: dict[_AssetIdentity, _MetalCarry],
        previous_assets: dict[_AssetIdentity, AssetValuation],
        current_assets: dict[_AssetIdentity, AssetValuation],
        current_values: dict[_AssetIdentity, Dezimal],
        value_on_day,
        period_flows: dict[_AssetIdentity, Dezimal],
        contributions: dict[_AssetIdentity, Dezimal],
        target_currency: str,
        rates: CurrencyConverter,
        provenance: set[GainsFlowProvenance],
        opening_day: bool,
    ) -> None:
        """Books what moved a metal group on ``day``. A carried purchase
        enters at what it is worth when it starts and contributes its cost on
        the day it was bought. A save books only its change in total weight
        beyond what was carried back to it: an increase is bought at what it
        is worth, contributing what the pieces explaining it cost, and a
        decrease is sold at what it is worth. Whatever happened to names,
        keys, dates, costs or the number of pieces, the same weight books
        nothing."""
        if not opening_day:
            for held_identity, carry in carries.items():
                already_held = (
                    held_identity in previous_assets
                    or carry.identity in previous_assets
                )
                for lot in carry.lots:
                    if lot.start != day:
                        continue
                    native_value = carry.lot_value(lot, day, rates)
                    value = (
                        self._convert(
                            native_value, carry.currency, target_currency, rates, day
                        )
                        if native_value is not None
                        else None
                    )
                    if value is None:
                        continue
                    contribution = (
                        self._convert(
                            lot.cost,
                            carry.currency,
                            target_currency,
                            rates,
                            lot.purchase_date,
                        )
                        if lot.cost is not None
                        else None
                    )
                    estimated = contribution is None and already_held
                    if contribution is None:
                        contribution = value
                    period_flows[carry.identity] += value
                    contributions[carry.identity] += contribution
                    provenance.add(
                        GainsFlowProvenance.QUANTITY_RESIDUAL
                        if estimated
                        else GainsFlowProvenance.OPENING_BASIS
                    )

        held_identities = {
            identity
            for identity in (*previous_assets, *current_assets)
            if identity[2].endswith(_HELD_METAL) and self._is_metal_group(identity)
        }
        for identity in held_identities:
            before = previous_assets.get(identity)
            after = current_assets.get(identity)
            weight_before = before.quantity if before is not None else Dezimal(0)
            weight_after = after.quantity if after is not None else Dezimal(0)
            carry = carries.get(identity)
            carried = carry.carried_into.get(day, Dezimal(0)) if carry else Dezimal(0)
            moved = weight_after - weight_before
            if moved > 0:
                moved -= min(carried, moved)
            if abs(moved) <= _METAL_WEIGHT_TOLERANCE:
                continue
            if weight_after > 0 and identity in current_values:
                unit_value = current_values[identity] / weight_after
            elif before is not None and weight_before > 0:
                worth = value_on_day(identity, before)
                if worth is None:
                    provenance.add(GainsFlowProvenance.UNKNOWN)
                    continue
                unit_value = worth / weight_before
            else:
                provenance.add(GainsFlowProvenance.UNKNOWN)
                continue
            flow = moved * unit_value
            if moved < 0:
                period_flows[identity] += flow
                contributions[identity] += flow
                provenance.add(GainsFlowProvenance.QUANTITY_RESIDUAL)
                continue
            costs = carry.purchases.get(day) if carry else None
            scheduled = (
                sum((weight for weight, _ in costs), Dezimal(0))
                if costs
                else Dezimal(0)
            )
            # weight with only its worth known, and the cost of the rest
            at_worth = moved
            native_cost = Dezimal(0)
            if scheduled > 0:
                at_worth = Dezimal(0)
                for weight, per_ounce in costs:
                    share = weight * moved / scheduled
                    if per_ounce is None:
                        at_worth += share
                    else:
                        native_cost += share * per_ounce
            cost = (
                self._convert(native_cost, identity[3], target_currency, rates, day)
                if native_cost != 0
                else Dezimal(0)
            )
            if cost is None:
                at_worth, cost = moved, Dezimal(0)
            worth = at_worth * unit_value
            contribution = cost + worth
            period_flows[identity] += flow
            contributions[identity] += contribution
            # weight added to a metal already held, with nothing saying what
            # it cost, is money read from the weight alone
            already_held = weight_before > 0 or (
                carry is not None and carry.identity in previous_assets
            )
            provenance.add(
                GainsFlowProvenance.QUANTITY_RESIDUAL
                if worth > 0 and already_held
                else GainsFlowProvenance.OPENING_BASIS
            )

    @staticmethod
    def _piece_lineage(valuation: AssetValuation, fallback: str) -> str:
        lot = valuation.lots[0] if valuation.lots else None
        if lot is not None and lot.piece_key:
            return lot.piece_key
        if lot is not None and lot.row_id:
            return lot.row_id
        return fallback

    @classmethod
    def _match_commodity_pieces(
        cls,
        pieces: list[AssetValuation],
        previous: list[tuple[str, str, AssetValuation]],
    ) -> list[Optional[str]]:
        """The asset key each piece continues, or None for a new piece."""
        keys: list[Optional[str]] = [None] * len(pieces)
        by_lineage = {lineage: key for key, lineage, _ in previous}
        claimed: set[str] = set()
        for offset, valuation in enumerate(pieces):
            stored = valuation.lots[0].piece_key if valuation.lots else None
            key = by_lineage.get(stored) if stored else None
            if key is not None and key not in claimed:
                keys[offset] = key
                claimed.add(key)

        # a row without a key pairs when the pairing by name is unique in both
        # directions; then any row pairs with an identical one of the same
        # metal, whatever its name (the same list saved again with new keys or
        # none, as an update or a tool may), which never moves any weight
        def traits(valuation: AssetValuation):
            lot = valuation.lots[0] if valuation.lots else None
            return (
                valuation.commodity_type,
                valuation.currency,
                valuation.quantity,
                valuation.cost_basis,
                lot.purchase_date if lot is not None else None,
            )

        by_name: dict[tuple, tuple[list[int], list[str]]] = defaultdict(
            lambda: ([], [])
        )
        for offset, valuation in enumerate(pieces):
            if keys[offset] is None:
                by_name[(valuation.commodity_type, valuation.asset_key)][0].append(
                    offset
                )
        for key, _, valuation in previous:
            if key not in claimed:
                by_name[(valuation.commodity_type, valuation.asset_key)][1].append(key)
        for offsets, before in by_name.values():
            offset = offsets[0] if len(offsets) == 1 else None
            if (
                offset is not None
                and len(before) == 1
                and not (pieces[offset].lots and pieces[offset].lots[0].piece_key)
            ):
                keys[offset] = before[0]
                claimed.add(before[0])
        remaining = [
            (key, traits(valuation))
            for key, _, valuation in previous
            if key not in claimed
        ]
        for offset, valuation in enumerate(pieces):
            if keys[offset] is not None:
                continue
            wanted = traits(valuation)
            for position, (key, seen) in enumerate(remaining):
                if seen == wanted:
                    keys[offset] = key
                    remaining.pop(position)
                    break
        return keys

    def _split_adjusted_quantity(self, flow: GainsFlow) -> Optional[Dezimal]:
        return self._adjusted_quantity(flow, flow.quantity)

    def _adjusted_quantity(
        self, flow: GainsFlow, quantity: Optional[Dezimal]
    ) -> Optional[Dezimal]:
        if quantity is None:
            return None
        return quantity * self._split_factor(
            flow.product_type, flow.asset_key, flow.moment.date()
        )

    def _split_factor(
        self, product_type: ProductType, asset_key: str, after: date
    ) -> Dezimal:
        splits = self._splits_by_key.get((product_type, asset_key))
        if not splits:
            return Dezimal(1)
        ratio = Dezimal(1)
        for split_day, split_ratio in splits.items():
            if after < split_day:
                ratio *= split_ratio
        return ratio

    def _value_unmatched_transfers(
        self,
        flows: list[GainsFlow],
        history_by_key: _PriceHistory,
    ) -> tuple[set[int], set[int]]:
        """Prices custody transfers that have no counterpart leg.

        Moving stock to another bank carries no amount. With no matching leg the
        holding is gone for good as far as the data shows, so the leg is valued
        at market and behaves like a sale, or a purchase on the way in.
        Returns the incoming and outgoing legs that could not be priced.
        """
        pairs = self._replay_transfer_pairs(flows)
        matched = set(pairs) | {id(outgoing) for outgoing in pairs.values()}
        unvalued_in: set[int] = set()
        unvalued_out: set[int] = set()
        for flow in flows:
            if flow.transaction_type not in _CUSTODY_TRANSFER_TYPES:
                continue
            if flow.product_type not in _REPLAY_PRODUCT_TYPES:
                continue
            if id(flow) in matched or flow.amount != 0:
                continue
            quantity = self._split_adjusted_quantity(flow)
            price = None
            if (
                quantity is not None
                and quantity > 0
                and flow.product_type in {ProductType.STOCK_ETF, ProductType.FUND}
            ):
                prices = history_by_key.get((flow.product_type, flow.asset_key))
                price = prices.at(flow.moment.date()) if prices else None
            if price is None:
                if flow.transaction_type == TxType.TRANSFER_OUT:
                    unvalued_out.add(id(flow))
                else:
                    unvalued_in.add(id(flow))
                continue
            flow.amount = quantity * price
        return unvalued_in, unvalued_out

    def _update_replay_position(
        self,
        positions: dict[_AssetIdentity, _ReplayPosition],
        flow: GainsFlow,
        identity: Optional[_AssetIdentity] = None,
        orphan_sell_flow_ids: Optional[set[int]] = None,
        inflow_book: Optional[Dezimal] = None,
    ) -> Optional[Dezimal]:
        """Returns the book value removed, so paired transfers can carry it over."""
        if flow.transaction_type not in _POSITION_CHANGING_TYPES:
            return None
        if identity is None:
            identity = self._flow_identity(flow)
        position = positions.setdefault(identity, _ReplayPosition())
        quantity = self._split_adjusted_quantity(flow)
        if flow.transaction_type in _INFLOW_TYPES:
            if inflow_book is not None:
                position.book_value += inflow_book
                if flow.amount > 0:
                    position.carried_gain += flow.amount - inflow_book
            else:
                cash = self._transaction_cash(flow)
                position.book_value += cash if cash is not None else flow.amount
            if position.quantity is not None and quantity is not None:
                position.quantity += quantity
            else:
                position.quantity = None
            return None
        removed = position.book_value
        if (
            position.quantity is not None
            and quantity is not None
            and position.quantity > 0
        ):
            ratio = min(quantity / position.quantity, Dezimal(1))
            position.book_value -= position.book_value * ratio
            position.carried_gain -= position.carried_gain * ratio
            position.quantity -= quantity
            if position.quantity <= 0:
                position.quantity = Dezimal(0)
                position.book_value = Dezimal(0)
        else:
            if (
                orphan_sell_flow_ids is not None
                and flow.transaction_type in _OUTFLOW_TYPES
                and quantity is not None
            ):
                orphan_sell_flow_ids.add(id(flow))
            position.quantity = Dezimal(0)
            position.book_value = Dezimal(0)
        return removed - position.book_value

    def _apply_split_cash_in_lieu(
        self,
        positions: dict[_AssetIdentity, _ReplayPosition],
        flow: GainsFlow,
        identity: _AssetIdentity,
    ) -> None:
        if flow.amount <= 0 or flow.price is None or flow.price <= 0:
            return
        position = positions.get(identity)
        if position is None or position.quantity is None or position.quantity <= 0:
            return
        cash_quantity = self._adjusted_quantity(flow, flow.amount / flow.price)
        if cash_quantity is None or cash_quantity <= 0:
            return
        removed_quantity = min(cash_quantity, position.quantity)
        removed_ratio = removed_quantity / position.quantity
        position.quantity -= removed_quantity
        position.book_value *= 1 - removed_ratio
        if position.quantity <= 0:
            position.quantity = Dezimal(0)
            position.book_value = Dezimal(0)

    def _carry_replay_transfer_book(
        self,
        positions: dict[_AssetIdentity, _ReplayPosition],
        replay_identity_by_key: dict[
            tuple[str, ProductType, str, str, str], _AssetIdentity
        ],
        transfer_pairs: dict[int, GainsFlow],
        incoming_by_outgoing: dict[int, GainsFlow],
        carried_books: dict[int, Dezimal],
        flow: GainsFlow,
        identity: Optional[_AssetIdentity],
        orphan_sell_flow_ids: Optional[set[int]] = None,
    ) -> Optional[Dezimal]:
        inflow_book: Optional[Dezimal] = None
        outgoing = transfer_pairs.get(id(flow))
        if outgoing is not None:
            inflow_book = carried_books.pop(id(outgoing), None)
            if inflow_book is None:
                # source leg not replayed yet: take what it is about to release
                source_identity = replay_identity_by_key.get(
                    self._identity_key(self._flow_identity(outgoing))
                )
                source = (
                    positions.get(source_identity)
                    if source_identity is not None
                    else None
                )
                if source is not None and source.book_value > 0:
                    quantity = self._split_adjusted_quantity(outgoing)
                    if (
                        source.quantity is not None
                        and quantity is not None
                        and source.quantity > 0
                    ):
                        ratio = min(quantity / source.quantity, Dezimal(1))
                        inflow_book = source.book_value * ratio
                    else:
                        inflow_book = source.book_value
        removed = self._update_replay_position(
            positions,
            flow,
            identity=identity,
            orphan_sell_flow_ids=orphan_sell_flow_ids,
            inflow_book=inflow_book,
        )
        if removed is not None and removed > 0:
            carried_books[id(flow)] = removed
            incoming = incoming_by_outgoing.get(id(flow))
            if incoming is not None and incoming.moment.date() > flow.moment.date():
                # the money left the source but has not reached the target yet,
                # so it has to stay on the books instead of vanishing
                source = positions.get(identity or self._flow_identity(flow))
                if source is not None:
                    proceeds = flow.amount if flow.amount > 0 else removed
                    source.in_flight.append((incoming.moment.date(), removed, proceeds))
        return removed

    async def _load_holding_splits(
        self,
        query: GainsTimelineQuery,
        snapshots: list[AssetSnapshot],
        flows: list[GainsFlow],
        yesterday: date,
        explicit_splits: Optional[list[GainsSplit]] = None,
    ) -> tuple[Optional[InstrumentHistoryLoader], dict[str, InstrumentDataRequest]]:
        self._splits_by_key = {}
        self._price_splits_by_key = {}

        def matches_split(product_type: ProductType, asset_key: str) -> bool:
            return any(
                asset_filter.product_type == product_type
                and (
                    not asset_filter.asset_keys or asset_key in asset_filter.asset_keys
                )
                for asset_filter in query.assets
            )

        def add_explicit_split(
            product_type: ProductType, asset_key: str, split_day: date, ratio: Dezimal
        ):
            if ratio <= 0:
                return
            ratios = self._splits_by_key.setdefault((product_type, asset_key), {})
            if recorded_split(split_day, ratio, ratios):
                # told by the transactions of another entity too
                return
            if split_day in ratios:
                raise ValueError(
                    f"Conflicting manual split ratios for {asset_key} on {split_day}."
                )
            ratios[split_day] = ratio

        for split in explicit_splits or []:
            if matches_split(split.product_type, split.asset_key):
                add_explicit_split(
                    split.product_type, split.asset_key, split.day, split.ratio
                )
        for flow in flows:
            if (
                flow.transaction_type == TxType.SPLIT
                and flow.split_ratio is not None
                and matches_split(flow.product_type, flow.asset_key)
            ):
                add_explicit_split(
                    flow.product_type,
                    flow.asset_key,
                    flow.moment.date(),
                    flow.split_ratio,
                )
        if (
            self._instrument_history_provider is None
            and self._instrument_price_history is None
        ):
            return None, {}
        upper = min(query.to_date or yesterday, yesterday)
        potential_replay, _ = self._replay_windows(
            flows, snapshots, query, yesterday, collect_days=False
        )
        history = await self._history.knowing(
            {
                (flow.product_type, flow.asset_key)
                for flow in flows
                if flow.product_type in (ProductType.STOCK_ETF, ProductType.FUND)
            }
            | {
                (valuation.product_type, valuation.asset_key)
                for snapshot in snapshots
                for valuation in snapshot.valuations
                if valuation.product_type == ProductType.STOCK_ETF
            }
        )
        transaction_events: dict[
            tuple[str, ProductType, str, str, str], list[tuple[date, Optional[Dezimal]]]
        ] = defaultdict(list)
        for flow in flows:
            if (
                flow.product_type == ProductType.STOCK_ETF
                and flow.transaction_type in _POSITION_CHANGING_TYPES
            ):
                transaction_events[
                    self._identity_key(self._flow_identity(flow))
                ].append((flow.moment.date(), self._signed_flow_quantity(flow)))
        transaction_totals = {}
        for identity, events in transaction_events.items():
            event_days = []
            quantities = [Dezimal(0)]
            unquantified = [0]
            for event_day, quantity in sorted(events, key=lambda item: item[0]):
                event_days.append(event_day)
                quantities.append(quantities[-1] + (quantity or Dezimal(0)))
                unquantified.append(unquantified[-1] + (quantity is None))
            transaction_totals[identity] = (event_days, quantities, unquantified)
        snapshot_quantities: dict[
            tuple[str, ProductType, str, str, str], tuple[date, Dezimal]
        ] = {}
        snapshot_requests: dict[str, InstrumentDataRequest] = {}
        snapshot_windows: dict[str, tuple[date, date]] = {}
        stock_flows = {
            self._identity_key(self._flow_identity(flow)): flow
            for flow in flows
            if flow.product_type == ProductType.STOCK_ETF
        }
        for identity, (first_day, last_day, _) in potential_replay.items():
            if identity[1] != ProductType.STOCK_ETF:
                continue
            flow = stock_flows.get(self._identity_key(identity))
            instrument_type = (
                InstrumentType.ETF
                if flow is not None and flow.equity_type == EquityType.ETF
                else InstrumentType.STOCK
            )
            snapshot_requests.setdefault(
                identity[2],
                InstrumentHistoryLoader.request_for(
                    identity[2],
                    instrument_type,
                    name=flow.name if flow is not None else None,
                    currency=identity[3],
                ),
            )
            existing = snapshot_windows.get(identity[2])
            snapshot_windows[identity[2]] = (
                min(existing[0], first_day) if existing else first_day,
                max(existing[1], last_day) if existing else last_day,
            )
        for snapshot in sorted(snapshots, key=lambda item: item.moment):
            snapshot_day = snapshot.moment.date()
            if snapshot_day > upper:
                continue
            for valuation in snapshot.valuations:
                if (
                    valuation.product_type != ProductType.STOCK_ETF
                    or valuation.quantity is None
                    or not self._matches(
                        valuation.product_type,
                        valuation.asset_key,
                        query.assets,
                        valuation.portfolio_name,
                        valuation.equity_type,
                        valuation.wallet_id,
                    )
                ):
                    continue
                identity = self._identity_key(
                    self._valuation_identity(snapshot.holder, valuation)
                )
                previous = snapshot_quantities.get(identity)
                snapshot_quantities[identity] = (snapshot_day, valuation.quantity)
                if previous is None or any(
                    previous[0] < split_day <= snapshot_day
                    for split_day in self._splits_by_key.get(
                        (valuation.product_type, valuation.asset_key), {}
                    )
                ):
                    continue
                event_days, quantities, unquantified = transaction_totals.get(
                    identity, ([], [Dezimal(0)], [0])
                )
                first_event = bisect_left(event_days, previous[0])
                last_event = bisect_right(event_days, snapshot_day)
                if (
                    unquantified[last_event] == unquantified[first_event]
                    and valuation.quantity - previous[1]
                    == quantities[last_event] - quantities[first_event]
                ):
                    continue
                asset_key = valuation.asset_key
                instrument_type = (
                    InstrumentType.ETF
                    if valuation.equity_type == EquityType.ETF
                    else InstrumentType.STOCK
                )
                snapshot_requests.setdefault(
                    asset_key,
                    InstrumentHistoryLoader.request_for(
                        asset_key, instrument_type, currency=valuation.currency
                    ),
                )
                existing = snapshot_windows.get(asset_key)
                snapshot_windows[asset_key] = (
                    min(existing[0], previous[0]) if existing else previous[0],
                    max(existing[1], snapshot_day) if existing else snapshot_day,
                )
        if snapshot_requests:
            snapshot_splits = await self._load_splits(
                snapshot_requests, snapshot_windows, history
            )
            for asset_key, splits in snapshot_splits.items():
                self._follow_splits(asset_key, splits, snapshots, flows)
        return history, snapshot_requests

    async def _load_replay_history(
        self,
        query: GainsTimelineQuery,
        snapshots: list[AssetSnapshot],
        flows: list[GainsFlow],
        yesterday: date,
        range_from: Optional[date],
        history: Optional[InstrumentHistoryLoader],
        split_requests: dict[str, InstrumentDataRequest],
        dated_holdings: _DatedHoldings,
    ) -> _PriceHistory:
        if self._instrument_history_provider is None or history is None:
            return {}
        upper = min(query.to_date or yesterday, yesterday)
        replay_windows, _ = self._replay_windows(
            flows,
            snapshots,
            query,
            yesterday,
            range_from,
            dated_flow_ids=dated_holdings.flow_ids,
        )
        if not replay_windows:
            return {}

        requests: dict[_InstrumentKey, InstrumentDataRequest] = {}
        windows_by_key: dict[_InstrumentKey, tuple[date, date]] = {}
        split_windows_by_key: dict[_InstrumentKey, tuple[date, date]] = {}
        names_by_key: dict[_InstrumentKey, str] = {}
        currencies_by_key: dict[_InstrumentKey, str] = {}
        etf_keys: set[_InstrumentKey] = set()
        flows_by_identity: dict[
            tuple[str, ProductType, str, str, str], list[GainsFlow]
        ] = defaultdict(list)
        for snapshot in snapshots:
            for valuation in snapshot.valuations:
                if valuation.equity_type == EquityType.ETF:
                    etf_keys.add((valuation.product_type, valuation.asset_key))
        for flow in flows:
            instrument_key = (flow.product_type, flow.asset_key)
            if flow.name and instrument_key not in names_by_key:
                names_by_key[instrument_key] = flow.name
            if flow.currency and instrument_key not in currencies_by_key:
                currencies_by_key[instrument_key] = flow.currency
            if flow.equity_type == EquityType.ETF:
                etf_keys.add(instrument_key)
            flows_by_identity[self._identity_key(self._flow_identity(flow))].append(
                flow
            )
        for identity, (first_day, last_day, tail_end) in replay_windows.items():
            product_type, asset_key = identity[1], identity[2]
            instrument_key = (product_type, asset_key)
            if product_type == ProductType.FUND:
                instrument_type = InstrumentType.MUTUAL_FUND
            elif product_type == ProductType.STOCK_ETF:
                instrument_type = (
                    InstrumentType.ETF
                    if instrument_key in etf_keys
                    else InstrumentType.STOCK
                )
            else:
                continue
            if instrument_key not in requests:
                requests[instrument_key] = InstrumentHistoryLoader.request_for(
                    asset_key,
                    instrument_type,
                    names_by_key.get(instrument_key),
                    currencies_by_key.get(instrument_key),
                )
            # a position still held after its last flow has to stay priced for
            # the rest of the replay instead of freezing at that day
            priced_until = (
                last_day
                if self._net_quantity_is_zero(
                    flows_by_identity.get(self._identity_key(identity), ())
                )
                else max(last_day, min(tail_end, upper))
            )
            current = windows_by_key.get(instrument_key)
            if current is None:
                windows_by_key[instrument_key] = (first_day, priced_until)
            else:
                windows_by_key[instrument_key] = (
                    min(current[0], first_day),
                    max(current[1], priced_until),
                )
            split_window = split_windows_by_key.get(instrument_key)
            split_windows_by_key[instrument_key] = (
                (min(split_window[0], first_day), max(split_window[1], last_day))
                if split_window
                else (first_day, last_day)
            )
        if not requests:
            return {}

        history_points: dict[_InstrumentKey, list] = {}
        for instrument_key, request in requests.items():
            product_type, asset_key = instrument_key
            window_start, window_end = windows_by_key[instrument_key]
            points = await history.history(
                InstrumentHistoryLoader.price_key(product_type, asset_key),
                request,
                window_start,
                window_end,
                yesterday,
            )
            if points:
                history_points[instrument_key] = points
        if history_points:
            remaining_requests = {
                key[1]: request
                for key, request in requests.items()
                if key[0] == ProductType.STOCK_ETF and key[1] not in split_requests
            }
            remaining_windows = {
                key[1]: window
                for key, window in split_windows_by_key.items()
                if key[0] == ProductType.STOCK_ETF and key[1] in remaining_requests
            }
            provider_splits = await self._load_splits(
                remaining_requests, remaining_windows, history
            )
            for asset_key, splits in provider_splits.items():
                self._follow_splits(asset_key, splits, snapshots, flows)
        return {
            key: self._prices_of_shares(key, points)
            for key, points in history_points.items()
        }

    def _follow_splits(
        self,
        asset_key: str,
        reported: dict[date, Dezimal],
        snapshots: list[AssetSnapshot],
        flows: list[GainsFlow],
    ):
        """Tells the splits a provider reports that changed how many shares there
        are from those that only changed the prices before them."""
        key = (ProductType.STOCK_ETF, asset_key)
        recorded = self._splits_by_key.get(key, {})
        followed = followed_splits(
            recorded, reported, self._share_counts(asset_key, snapshots, flows)
        )
        self._splits_by_key[key] = followed
        self._price_splits_by_key[key] = {
            # another ratio may be recorded for that day, as 1 to discard it
            day: ratio / followed.get(day, Dezimal(1))
            for day, ratio in reported.items()
            if ratio > 0 and not recorded_split(day, ratio, followed)
        }

    def _share_counts(
        self, asset_key: str, snapshots: list[AssetSnapshot], flows: list[GainsFlow]
    ) -> list[ShareCounts]:
        """The shares of a stock each holding of it shows, and what moved them."""
        records: dict[tuple, dict[date, tuple[datetime, Dezimal]]] = defaultdict(dict)
        moves: dict[tuple, list[ShareMove]] = defaultdict(list)
        unknown: set[tuple] = set()
        for snapshot in snapshots:
            for valuation in snapshot.valuations:
                if (
                    valuation.product_type != ProductType.STOCK_ETF
                    or valuation.asset_key != asset_key
                    or valuation.quantity is None
                ):
                    continue
                identity = self._identity_key(
                    self._valuation_identity(snapshot.holder, valuation)
                )
                day = snapshot.moment.date()
                known = records[identity].get(day)
                if known is None or known[0] <= snapshot.moment:
                    records[identity][day] = (snapshot.moment, valuation.quantity)
        for flow in flows:
            if (
                flow.product_type != ProductType.STOCK_ETF
                or flow.asset_key != asset_key
                or flow.transaction_type not in _POSITION_CHANGING_TYPES
            ):
                continue
            identity = self._identity_key(self._flow_identity(flow))
            quantity = self._signed_flow_quantity(flow)
            if quantity is None:
                unknown.add(identity)
            else:
                moves[identity].append(ShareMove(flow.moment.date(), quantity))
        hand_kept = self._hand_kept_holders(snapshots)
        return [
            ShareCounts(
                records=[
                    HoldingRecord(day, shares)
                    for day, (_, shares) in sorted(by_day.items())
                ],
                moves=moves[identity],
                delay_days=0 if identity[0] in hand_kept else REPORT_DAYS,
            )
            for identity, by_day in records.items()
            if identity not in unknown
        ]

    def _prices_of_shares(
        self, key: _InstrumentKey, points: list[InstrumentPricePoint]
    ) -> _DailyPrices:
        """The price each day of the shares that are held now, without what the
        provider divided it by when no shares were given for it."""
        factor = split_factor_from(self._price_splits_by_key.get(key, {}))
        return _DailyPrices(
            {
                point.date: point.price * factor(point.date)
                if (point.source or "").lower() in SPLIT_ADJUSTED_SOURCES
                else point.price
                for point in points
            }
        )

    def _net_quantity_is_zero(self, flows) -> bool:
        quantity = Dezimal(0)
        has_quantified = False
        for flow in flows:
            if flow.transaction_type == TxType.SPLIT and flow.amount > 0:
                if flow.price is None or flow.price <= 0:
                    return False
                cash_quantity = self._adjusted_quantity(flow, flow.amount / flow.price)
                if cash_quantity is None:
                    return False
                quantity -= cash_quantity
                continue
            if flow.transaction_type not in _POSITION_CHANGING_TYPES:
                continue
            adjusted_quantity = self._split_adjusted_quantity(flow)
            if adjusted_quantity is None:
                return False
            has_quantified = True
            if flow.transaction_type in _INFLOW_TYPES:
                quantity += adjusted_quantity
            else:
                quantity -= adjusted_quantity
        return has_quantified and quantity <= 0

    async def _load_splits(
        self,
        requests: dict[str, InstrumentDataRequest],
        windows_by_key: dict[str, tuple[date, date]],
        history: Optional[InstrumentHistoryLoader] = None,
    ) -> dict[str, dict[date, Dezimal]]:
        today = datetime.now(tzlocal()).date()
        return await (history or self._history).splits(requests, windows_by_key, today)

    def _route_to_holdings(
        self,
        snapshots: list[AssetSnapshot],
        flows: list[GainsFlow],
        settlements: list[GainsSettlement],
    ) -> dict[int, str]:
        """Books each leg against the holding it explains.

        Hand-entered and sheet holdings are snapshotted apart from what the
        entity reports, while legs are recorded against its accounts. A leg
        moves to the entity's holding of its asset, preferring one of its own
        source, then the account it was booked to, then any other source.

        A coin can be valued in one currency and have been paid in another.
        Returns, by the id of the leg, the currency of the holding for the ones
        that have to be brought to it.
        """
        valued_in: dict[int, str] = {}
        virtual: dict[str, dict[DataSource, str]] = defaultdict(dict)
        for snapshot in snapshots:
            if snapshot.entity_id is not None and snapshot.source not in (
                None,
                DataSource.REAL,
            ):
                virtual[snapshot.entity_id][snapshot.source] = snapshot.holder
        coin_holders = {
            flow.holder for flow in flows if flow.product_type == ProductType.CRYPTO
        }
        if not virtual and not coin_holders:
            return valued_in
        held: dict[str, set[tuple[ProductType, str, str]]] = defaultdict(set)
        saves: dict[tuple[str, str], dict[date, list[str]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for snapshot in snapshots:
            if snapshot.entity_id not in virtual and (
                snapshot.holder not in coin_holders
            ):
                continue
            for valuation in snapshot.valuations:
                held[snapshot.holder].add(
                    (valuation.product_type, valuation.asset_key, valuation.currency)
                )
                if valuation.product_type == ProductType.CRYPTO:
                    saves[(snapshot.holder, valuation.asset_key)][
                        snapshot.moment.date()
                    ].append(valuation.currency)
        save_days = {coin: sorted(days) for coin, days in saves.items()}
        never_seen: dict[tuple[str, str], list[GainsFlow]] = defaultdict(list)
        for item in [*flows, *settlements]:
            is_coin = item.product_type == ProductType.CRYPTO
            holders = virtual.get(item.entity_id) if item.entity_id else None
            if not holders and not is_coin:
                continue
            holders = holders or {}
            own = holders.get(item.source)
            candidates = [own] if own is not None else []
            candidates.append(item.holder)
            candidates.extend(
                holder for _, holder in sorted(holders.items()) if holder != own
            )
            # the coins an account shows are explained by its own legs, whatever
            # the currency
            shown_by_account = (
                is_coin and own is None and (item.holder, item.asset_key) in save_days
            )
            if not shown_by_account:
                asset = (item.product_type, item.asset_key, item.currency)
                holder = next(
                    (holder for holder in candidates if asset in held[holder]), None
                )
                if holder is not None:
                    item.holder = holder
                    continue
            if not is_coin:
                continue
            holder = next(
                (
                    holder
                    for holder in candidates
                    if (holder, item.asset_key) in save_days
                ),
                None,
            )
            if holder is None:
                never_seen[(item.holder, item.asset_key)].append(item)
                continue
            # the save that shows the leg tells the currency it is valued in
            item.holder = holder
            days = save_days[(holder, item.asset_key)]
            index = min(bisect_left(days, item.moment.date()), len(days) - 1)
            currencies = saves[(holder, item.asset_key)][days[index]]
            self._bring_to(item, currencies, valued_in)
        for legs in never_seen.values():
            # sold without any save showing it: its legs have to match
            if self._ends_empty(legs):
                paid_in = {self._dollars_if_pegged(leg.currency) for leg in legs}
                currency = paid_in.pop() if len(paid_in) == 1 else FX_HISTORY_BASE
                for leg in legs:
                    self._bring_to(leg, [currency], valued_in)
        return valued_in

    @staticmethod
    def _alternatives_never_saved(
        snapshots: list[AssetSnapshot],
        flows: list[GainsFlow],
        settlements: list[GainsSettlement],
    ) -> list[AssetSnapshot]:
        """Saves for the alternatives written down by hand when they were already
        over, which no position ever held: each one in a holder of its own, worth
        what it cost from its purchase to its end. Without them, what was won or
        lost would not count."""
        saved = {
            (snapshot.entity_id, valuation.asset_key)
            for snapshot in snapshots
            for valuation in snapshot.valuations
            if valuation.product_type == ProductType.ALTERNATIVE
        }
        legs: dict[tuple[Optional[str], str], list[GainsFlow]] = defaultdict(list)
        for flow in flows:
            asset = (flow.entity_id, flow.asset_key)
            if flow.closed_on is not None and asset not in saved:
                legs[asset].append(flow)
        rebuilt = []
        for asset, own in legs.items():
            entity_id, asset_key = asset
            own.sort(
                key=lambda leg: (
                    leg.moment.date(),
                    leg.transaction_type != TxType.INVESTMENT,
                )
            )
            if own[0].transaction_type != TxType.INVESTMENT:
                continue
            closed_on = own[0].closed_on
            for leg in own:
                if (
                    leg.transaction_type == TxType.INVESTMENT
                    and leg.moment.date() >= closed_on
                ):
                    # a day has a single point: what it cost would never be seen
                    leg.moment = datetime.combine(
                        closed_on - timedelta(days=1), dt_time.min, tzlocal()
                    )
            holder = f"{own[0].holder}|{asset_key}"
            pending = Dezimal(0)
            held: dict[date, AssetSnapshot] = {}
            for leg in own:
                leg.holder = holder
                if leg.transaction_type == TxType.INVESTMENT:
                    pending += leg.amount
                elif leg.transaction_type in (TxType.REPAYMENT, TxType.SELL):
                    pending = max(pending - leg.amount, Dezimal(0))
                held[leg.moment.date()] = AssetSnapshot(
                    holder=holder,
                    moment=leg.moment,
                    valuations=[
                        AssetValuation(
                            product_type=ProductType.ALTERNATIVE,
                            asset_key=asset_key,
                            currency=leg.currency,
                            market_value=pending,
                            cost_basis=pending,
                        )
                    ],
                    entity_id=entity_id,
                    source=DataSource.MANUAL,
                )
            rebuilt.extend(save for day, save in held.items() if day < closed_on)
            rebuilt.append(
                AssetSnapshot(
                    holder=holder,
                    moment=datetime.combine(closed_on, dt_time.max, tzlocal()),
                    entity_id=entity_id,
                    source=DataSource.MANUAL,
                )
            )
            for settlement in settlements:
                if (settlement.entity_id, settlement.asset_key) == asset:
                    settlement.holder = holder
        return rebuilt

    @staticmethod
    def _end_alternatives(
        snapshots: list[AssetSnapshot], flows: list[GainsFlow]
    ) -> list[AssetSnapshot]:
        """Takes the alternatives written down by hand out of their holder since the
        day they ended, which may have been told later. Returns the saves for the
        days without one."""
        ended: dict[str, dict[str, date]] = defaultdict(dict)
        for flow in flows:
            if flow.closed_on is not None and flow.told_order is not None:
                ended[flow.holder][flow.asset_key] = flow.closed_on
        saves: dict[str, list[AssetSnapshot]] = defaultdict(list)
        for snapshot in sorted(snapshots, key=lambda snapshot: snapshot.moment):
            if snapshot.holder in ended:
                saves[snapshot.holder].append(snapshot)
        added = []
        for holder, own_saves in saves.items():
            days = [save.moment.date() for save in own_saves]
            for closed_on in set(ended[holder].values()):
                index = bisect_left(days, closed_on)
                if index and closed_on not in days[index : index + 1]:
                    added.append(
                        replace(
                            own_saves[index - 1],
                            moment=datetime.combine(closed_on, dt_time.max, tzlocal()),
                        )
                    )
            for save in (*own_saves, *added):
                if save.holder == holder:
                    save.valuations = [
                        valuation
                        for valuation in save.valuations
                        if valuation.product_type != ProductType.ALTERNATIVE
                        or ended[holder].get(valuation.asset_key, date.max)
                        > save.moment.date()
                    ]
        return added

    @staticmethod
    def _find_told_in_saves(
        snapshots: list[AssetSnapshot], flows: list[GainsFlow]
    ) -> None:
        """Tells when each movement of an alternative written down by hand is seen:
        in the first save since its day, as all of them are put in step with it.
        Before its first save, it is held since its purchase."""
        recorded = [flow for flow in flows if flow.told_order is not None]
        holders = {flow.holder for flow in recorded}
        saves: dict[str, list[tuple[date, date]]] = defaultdict(list)
        first_saves: dict[tuple[str, str], date] = {}
        for snapshot in sorted(snapshots, key=lambda snapshot: snapshot.moment):
            if snapshot.holder not in holders:
                continue
            day = snapshot.moment.date()
            saves[snapshot.holder].append((snapshot.saved_on or day, day))
            for valuation in snapshot.valuations:
                if valuation.product_type == ProductType.ALTERNATIVE:
                    first_saves.setdefault((snapshot.holder, valuation.asset_key), day)
        bought_on: dict[tuple[str, str], date] = {}
        for flow in recorded:
            if flow.transaction_type == TxType.INVESTMENT:
                bought_on.setdefault((flow.holder, flow.asset_key), flow.moment.date())
        for flow in recorded:
            day, asset = flow.moment.date(), (flow.holder, flow.asset_key)
            first_save = first_saves.get(asset)
            if first_save is None:
                continue
            if day < first_save:
                if bought_on.get(asset, date.max) <= day:
                    flow.shown_on = day
                continue
            if (
                flow.transaction_type != TxType.INVESTMENT
                and flow.transaction_type not in _PRINCIPAL_RETURN_TYPES
            ):
                flow.shown_on = day
                continue
            own_saves = saves[flow.holder]
            index = bisect_left(own_saves, (day, date.min))
            seen_on = own_saves[index][1] if index < len(own_saves) else None
            flow.shown_on = min(
                (known for known in (seen_on, flow.closed_on) if known), default=None
            )

    def _ends_empty(self, legs: list[GainsFlow]) -> bool:
        """Whether the last leg left nothing. A sale of units nobody recorded
        coming in does not make up for a later purchase."""
        held = Dezimal(0)
        for leg in sorted(legs, key=lambda leg: leg.moment):
            if leg.transaction_type not in _POSITION_CHANGING_TYPES:
                continue
            quantity = self._signed_flow_quantity(leg)
            if quantity is None:
                return False
            held = max(held + quantity, Dezimal(0))
        return held == 0

    @staticmethod
    def _dollars_if_pegged(currency: str) -> str:
        return "USD" if currency.upper() in USD_STABLECOINS else currency

    @classmethod
    def _bring_to(
        cls, leg: GainsFlow, currencies: list[str], valued_in: dict[int, str]
    ) -> None:
        if leg.currency in currencies:
            return
        leg.currency = cls._dollars_if_pegged(leg.currency)
        if leg.currency not in currencies:
            valued_in[id(leg)] = currencies[0]

    def _restate_flows(
        self,
        flows: list[GainsFlow],
        valued_in: dict[int, str],
        rates: CurrencyConverter,
    ) -> None:
        """Brings the legs of a coin paid in another currency to the one it is
        valued in, at the rate of their day."""
        for flow in flows:
            currency = valued_in[id(flow)]
            day = flow.moment.date()

            def restated(value: Optional[Dezimal]) -> Optional[Dezimal]:
                if value is None:
                    return None
                return self._convert(value, flow.currency, currency, rates, day)

            amount, fees, retentions = (
                restated(flow.amount),
                restated(flow.fees),
                restated(flow.retentions),
            )
            if amount is None or fees is None or retentions is None:
                continue
            flow.price = restated(flow.price)
            flow.net_amount = restated(flow.net_amount)
            flow.amount, flow.fees, flow.retentions = amount, fees, retentions
            flow.currency = currency

    @staticmethod
    def _snapshot_identity_for_replay(
        identity: _AssetIdentity, same_key: list[_AssetIdentity]
    ) -> Optional[_AssetIdentity]:
        if identity in same_key:
            return identity
        return same_key[0] if len(same_key) == 1 else None

    def _overlay_replay_on_snapshot(
        self,
        snapshot: AssetValuation,
        position: _ReplayPosition,
        day: date,
        history_by_key: Optional[_PriceHistory],
        snapshot_day: date,
        rates: CurrencyConverter,
    ) -> Optional[AssetValuation]:
        replay_qty = position.quantity
        if (replay_qty is None or replay_qty == 0) and position.book_value <= 0:
            return None
        quantity = snapshot.quantity
        price_quantity = None
        if quantity is not None and replay_qty is not None:
            price_quantity = (
                quantity
                * self._split_factor(
                    snapshot.product_type, snapshot.asset_key, snapshot_day
                )
                + replay_qty
            )
            quantity = price_quantity / self._split_factor(
                snapshot.product_type, snapshot.asset_key, day
            )
            if quantity < 0:
                quantity = Dezimal(0)
                price_quantity = Dezimal(0)
        elif quantity is None:
            price_quantity = replay_qty
            if replay_qty is not None:
                quantity = replay_qty / self._split_factor(
                    snapshot.product_type, snapshot.asset_key, day
                )
        cost_basis = snapshot.cost_basis
        cost_currency = snapshot.cost_currency
        if position.book_value != 0:
            if cost_basis is None:
                cost_basis, cost_currency = position.book_value, None
            else:
                book_value = self._convert(
                    position.book_value,
                    snapshot.currency,
                    self._cost_currency(snapshot),
                    rates,
                    day,
                )
                cost_basis = cost_basis + book_value if book_value is not None else None
        market_value = snapshot.market_value + position.book_value
        if (
            quantity is not None
            and quantity > 0
            and history_by_key
            and snapshot.product_type in {ProductType.STOCK_ETF, ProductType.FUND}
        ):
            prices = history_by_key.get((snapshot.product_type, snapshot.asset_key))
            if prices:
                price = prices.at(day)
                if price is not None:
                    market_value = (price_quantity or quantity) * price
        return replace(
            snapshot,
            quantity=quantity,
            cost_basis=cost_basis,
            cost_currency=cost_currency,
            market_value=market_value,
        )

    def _replay_valuation(
        self,
        identity: _AssetIdentity,
        position: _ReplayPosition,
        day: Optional[date] = None,
        history_by_key: Optional[_PriceHistory] = None,
        rates=None,
        target_currency: Optional[str] = None,
    ) -> AssetValuation:
        quantity, book_value, prices, last_price, valuation = position.valued
        if quantity is not position.quantity or book_value is not position.book_value:
            valuation = None
            prices = (
                history_by_key.get(identity[1:3])
                if history_by_key
                and identity[1] in {ProductType.STOCK_ETF, ProductType.FUND}
                and position.quantity is not None
                and position.quantity > 0
                else None
            )
        price = prices.at(day) if prices and day is not None else None
        if valuation is not None and last_price is price and not position.in_flight:
            return valuation
        # holding no units means there is no price to be missing: the book
        # amount is already the exact figure
        position.unpriced = (
            price is None
            and position.book_value > 0
            and (position.quantity is None or position.quantity > 0)
        )
        (
            _,
            product_type,
            asset_key,
            currency,
            portfolio_name,
            equity_type,
            wallet_id,
        ) = identity
        market_value = (
            position.quantity * price
            if price is not None
            else position.book_value + position.carried_gain
        )
        cost_basis = position.book_value
        if day is not None and position.in_flight:
            in_flight_book, in_flight_value = position.in_flight_at(day)
            market_value += in_flight_value
            cost_basis += in_flight_book
        valuation = AssetValuation(
            product_type=product_type,
            asset_key=asset_key,
            currency=currency,
            market_value=market_value,
            quantity=position.quantity,
            cost_basis=cost_basis,
            portfolio_name=portfolio_name or None,
            equity_type=EquityType(equity_type) if equity_type else None,
            wallet_id=UUID(wallet_id) if wallet_id else None,
        )
        position.valued = (
            position.quantity,
            position.book_value,
            prices,
            price,
            valuation,
        )
        return valuation

    @staticmethod
    def _retain_fixed_income_terms(
        previous: Optional[AssetValuation],
        current: AssetValuation,
    ) -> AssetValuation:
        if (
            previous is None
            or current.product_type not in _FIXED_INCOME_TYPES
            or previous.product_type != current.product_type
        ):
            return current
        interest_rate = current.interest_rate
        extended_interest_rate = current.extended_interest_rate
        if interest_rate in (None, Dezimal(0)) and previous.interest_rate not in (
            None,
            Dezimal(0),
        ):
            interest_rate = previous.interest_rate
        if extended_interest_rate in (None, Dezimal(0)) and (
            previous.extended_interest_rate not in (None, Dezimal(0))
        ):
            extended_interest_rate = previous.extended_interest_rate
        if (
            interest_rate == current.interest_rate
            and extended_interest_rate == current.extended_interest_rate
        ):
            return current
        return replace(
            current,
            interest_rate=interest_rate,
            extended_interest_rate=extended_interest_rate,
        )

    @staticmethod
    def _valuation_identity(holder: str, valuation: AssetValuation) -> _AssetIdentity:
        return (
            holder,
            valuation.product_type,
            valuation.asset_key,
            valuation.currency,
            valuation.portfolio_name or "",
            valuation.equity_type.value if valuation.equity_type else "",
            str(valuation.wallet_id) if valuation.wallet_id else "",
        )

    @staticmethod
    def _flow_identity(flow: GainsFlow) -> _AssetIdentity:
        return (
            flow.holder,
            flow.product_type,
            flow.asset_key,
            flow.currency,
            flow.portfolio_name or "",
            flow.equity_type.value if flow.equity_type else "",
            str(flow.wallet_id) if flow.wallet_id else "",
        )

    @staticmethod
    def _identity_key(
        identity: _AssetIdentity,
    ) -> tuple[str, ProductType, str, str, str]:
        holder, product_type, asset_key, currency, _, _, wallet_id = identity
        return holder, product_type, asset_key, currency, wallet_id

    @staticmethod
    def _requires_market_position_observation(flow: GainsFlow) -> bool:
        return (
            flow.product_type not in _FIXED_INCOME_TYPES
            and flow.transaction_type in _POSITION_CHANGING_TYPES
            and flow.quantity is not None
        )

    def _confirmed_after_range(
        self,
        identity: _AssetIdentity,
        flow: GainsFlow,
        last: Optional[AssetValuation],
        next_snapshots: dict[str, AssetSnapshot],
    ) -> bool:
        """A leg still waiting at the end of the series is not unreconciled when
        the holder's next snapshot, past the end, already moved the position its
        way: a trade recorded today with an earlier date is confirmed by today's."""
        snapshot = next_snapshots.get(identity[0])
        quantity = self._signed_flow_quantity(flow)
        if snapshot is None or quantity is None:
            return False
        following = next(
            (
                valuation
                for valuation in snapshot.valuations
                if self._valuation_identity(snapshot.holder, valuation) == identity
            ),
            None,
        )
        if (last is not None and last.quantity is None) or (
            following is not None and following.quantity is None
        ):
            return False
        before = last.quantity if last is not None else Dezimal(0)
        after = following.quantity if following is not None else Dezimal(0)
        return (after - before) * quantity > 0

    @staticmethod
    def _market_position_change_is_observed(
        previous: Optional[AssetValuation], current: Optional[AssetValuation]
    ) -> bool:
        if previous is None or current is None:
            return True
        if previous.quantity is None or current.quantity is None:
            return True
        return previous.quantity != current.quantity

    def _defer_market_flow(
        self,
        pending_market_flows: dict[_AssetIdentity, list[GainsFlow]],
        pending_market_anchors: dict[_AssetIdentity, Optional[Dezimal]],
        identity: _AssetIdentity,
        flow: GainsFlow,
        previous_assets: dict[_AssetIdentity, AssetValuation],
        snapshot_day: date,
    ):
        if identity not in pending_market_flows:
            previous = previous_assets.get(identity)
            quantity = previous.quantity if previous is not None else Dezimal(0)
            pending_market_anchors[identity] = (
                quantity * self._split_factor(identity[1], identity[2], snapshot_day)
                if quantity is not None
                else None
            )
        pending_market_flows[identity].append(flow)

    @staticmethod
    def _signed_flow_quantity(flow: GainsFlow) -> Optional[Dezimal]:
        if flow.quantity is None:
            return None
        if flow.transaction_type in _INFLOW_TYPES:
            return flow.quantity
        return -flow.quantity

    def _pending_residual_match(
        self,
        pending: list[GainsFlow],
        inferred: Dezimal,
        unit_value: Optional[Dezimal],
        day: date,
        previous: AssetValuation,
        current: AssetValuation,
        previous_day: Optional[date],
    ) -> Optional[tuple[GainsFlow, Dezimal]]:
        if unit_value is None or unit_value <= 0:
            return None
        residual_quantity = inferred / unit_value
        exact = []
        partial = []
        for flow in pending:
            if flow.transaction_type not in HOLDING_TRADE_TX_TYPES:
                continue
            quantity = self._adjusted_quantity(flow, self._signed_flow_quantity(flow))
            if quantity is None or quantity == 0:
                continue
            quantity /= self._split_factor(flow.product_type, flow.asset_key, day)
            if quantity * residual_quantity <= 0:
                continue
            fraction = abs(residual_quantity / quantity)
            if abs(fraction - 1) <= QUANTITY_MATCH_TOLERANCE:
                exact.append((flow, Dezimal(1)))
            elif fraction < 1:
                if (
                    previous.cost_basis is None
                    or current.cost_basis is None
                    or previous.cost_currency != current.cost_currency
                    or (
                        current.cost_currency is not None
                        and current.cost_currency != flow.currency
                    )
                ):
                    continue
                if flow.transaction_type in HOLDING_INFLOW_TX_TYPES:
                    cost_change = current.cost_basis - previous.cost_basis
                    cash = self._transaction_cash(flow)
                    expected_cost = cash * fraction if cash is not None else None
                else:
                    cost_change = previous.cost_basis - current.cost_basis
                    previous_quantity = previous.quantity
                    if previous_quantity is not None and previous_day is not None:
                        previous_quantity *= self._split_factor(
                            flow.product_type, flow.asset_key, previous_day
                        )
                        previous_quantity /= self._split_factor(
                            flow.product_type, flow.asset_key, day
                        )
                    expected_cost = (
                        previous.cost_basis * abs(residual_quantity) / previous_quantity
                        if previous_quantity is not None and previous_quantity > 0
                        else None
                    )
                if expected_cost is not None and abs(
                    cost_change - expected_cost
                ) <= Dezimal("0.02"):
                    partial.append((flow, fraction))
        if len(exact) == 1:
            return exact[0]
        if not exact and len(partial) == 1:
            return partial[0]
        return None

    @staticmethod
    def _proportional_flow(flow: GainsFlow, fraction: Dezimal) -> GainsFlow:
        return replace(
            flow,
            amount=flow.amount * fraction,
            quantity=flow.quantity * fraction if flow.quantity is not None else None,
            net_amount=flow.net_amount * fraction
            if flow.net_amount is not None
            else None,
            fees=flow.fees * fraction,
            retentions=flow.retentions * fraction,
        )

    def _releasable_market_flows(
        self,
        flows: list[GainsFlow],
        anchor: Optional[Dezimal],
        current: Optional[AssetValuation],
        day: date,
        allow_stale: bool = True,
    ) -> list[GainsFlow]:
        if anchor is None or current is None or current.quantity is None:
            return list(flows)
        slack = quantity_slack(current.product_type)
        remaining = (
            current.quantity
            * self._split_factor(current.product_type, current.asset_key, day)
            - anchor
        )
        signed = [
            self._adjusted_quantity(flow, self._signed_flow_quantity(flow))
            for flow in flows
        ]
        if all(quantity is not None for quantity in signed):
            total = sum(signed, Dezimal(0))
            if abs(total - remaining) <= quantity_tolerance(total, slack):
                return list(flows)
        selected, unexplained = self._match_market_flows(
            flows, signed, remaining, day, allow_stale
        )
        round_trip = (
            self._settled_round_trip_indices(flows, signed, day)
            if allow_stale
            else set()
        )
        # a settled round trip cannot explain the move, so it is never split up
        if (
            round_trip
            and not round_trip <= selected
            and abs(unexplained) > quantity_tolerance(remaining, slack)
        ):
            selected, _ = self._match_market_flows(
                flows, signed, remaining, day, allow_stale, round_trip
            )
        return [flow for index, flow in enumerate(flows) if index in selected]

    def _match_market_flows(
        self,
        flows: list[GainsFlow],
        signed: list[Optional[Dezimal]],
        remaining: Dezimal,
        day: date,
        allow_stale: bool,
        preselected: Optional[set[int]] = None,
    ) -> tuple[set[int], Dezimal]:
        stale_before = day - timedelta(days=_INFLOW_SETTLE_DAYS)
        selected: set[int] = set(preselected or ())
        for index in selected:
            remaining -= signed[index] or Dezimal(0)
        for index, flow in enumerate(flows):
            if index in selected:
                continue
            if signed[index] is None or (
                allow_stale
                and flow.moment.date() <= stale_before
                and flow.transaction_type not in HOLDING_TRADE_TX_TYPES
            ):
                selected.add(index)
                remaining -= signed[index] or Dezimal(0)
        # the waiting legs that add up to the move, or the largest that fit it
        candidates = [index for index in range(len(flows)) if index not in selected]
        chosen, remaining = match_legs(
            [
                PendingLeg(
                    quantity=signed[index],
                    day=flows[index].moment.date(),
                    kind=flows[index].transaction_type,
                    cash=self._transaction_cash(flows[index]),
                )
                for index in candidates
            ],
            remaining,
            # hand-kept trades are often recorded late, so the legs adding up to
            # the move are the ones it shows; reported ones keep the quick choice
            exact=bool(flows) and flows[0].holder in self._reconstructed_holders,
            slack=quantity_slack(flows[0].product_type) if flows else SHARE_SLACK,
        )
        selected.update(candidates[position] for position in chosen)
        return selected, remaining

    @staticmethod
    def _settled_round_trip_indices(
        flows: list[GainsFlow], signed: list[Optional[Dezimal]], day: date
    ) -> set[int]:
        settled_before = day - timedelta(days=_INFLOW_SETTLE_DAYS)
        legs = {
            index: quantity
            for index, (flow, quantity) in enumerate(zip(flows, signed))
            if flow.transaction_type in HOLDING_TRADE_TX_TYPES
            and quantity is not None
            and quantity != 0
            and flow.moment.date() <= settled_before
        }
        bought = sum(
            (quantity for quantity in legs.values() if quantity > 0), Dezimal(0)
        )
        sold = -sum(
            (quantity for quantity in legs.values() if quantity < 0), Dezimal(0)
        )
        if (
            bought <= 0
            or sold <= 0
            or abs(bought - sold) > QUANTITY_MATCH_TOLERANCE * min(bought, sold)
        ):
            return set()
        return set(legs)

    def _settled_round_trip(self, flows: list[GainsFlow], day: date) -> list[GainsFlow]:
        signed = [
            self._adjusted_quantity(flow, self._signed_flow_quantity(flow))
            for flow in flows
        ]
        legs = self._settled_round_trip_indices(flows, signed, day)
        return [flow for index, flow in enumerate(flows) if index in legs]

    @staticmethod
    def _has_in_flight_market_flow(flows: list[GainsFlow], day: date) -> bool:
        settled_before = day - timedelta(days=_INFLOW_SETTLE_DAYS)
        return any(flow.moment.date() > settled_before for flow in flows)

    def _position_moves_while_legs_settle(
        self,
        upcoming_snapshots: dict[date, list[AssetSnapshot]],
        identity: _AssetIdentity,
        current: Optional[AssetValuation],
        day: date,
        newest_leg_day: date,
    ) -> bool:
        settles_by = newest_leg_day + timedelta(days=_LATE_SETTLE_DAYS)
        upcoming = day + timedelta(days=1)
        while upcoming <= settles_by:
            holder_snapshots = [
                snapshot
                for snapshot in upcoming_snapshots.get(upcoming, [])
                if snapshot.holder == identity[0]
            ]
            if holder_snapshots:
                latest = max(holder_snapshots, key=lambda snapshot: snapshot.moment)
                valuation = next(
                    (
                        valuation
                        for valuation in latest.valuations
                        if self._valuation_identity(latest.holder, valuation)
                        == identity
                    ),
                    None,
                )
                if self._market_position_change_is_observed(current, valuation):
                    return True
            upcoming += timedelta(days=1)
        return False

    def _record_observed_market_flows(
        self,
        pending_market_flows: dict[_AssetIdentity, list[GainsFlow]],
        pending_market_anchors: dict[_AssetIdentity, Optional[Dezimal]],
        day: date,
        changed_identities: set[_AssetIdentity],
        previous_assets: dict[_AssetIdentity, AssetValuation],
        current_assets: dict[_AssetIdentity, AssetValuation],
        period_flows: dict[_AssetIdentity, Dezimal],
        contributions: dict[_AssetIdentity, Dezimal],
        unreconciled_flows: dict[_AssetIdentity, list[GainsFlow]],
        target_currency: str,
        rates,
        accrual_mode: FixedIncomeAccrual,
        provenance: set[GainsFlowProvenance],
        replay_keys: Optional[set[tuple[str, ProductType, str, str, str]]] = None,
        excluded_flow_ids: Optional[set[int]] = None,
        upcoming_snapshots: Optional[dict[date, list[AssetSnapshot]]] = None,
    ):
        replay_keys = replay_keys or set()
        for identity in changed_identities:
            if self._identity_key(identity) in replay_keys:
                continue
            flows = pending_market_flows.get(identity)
            if not flows:
                continue
            if self._market_position_change_is_observed(
                previous_assets.get(identity), current_assets.get(identity)
            ):
                released = self._releasable_market_flows(
                    flows,
                    pending_market_anchors.get(identity),
                    current_assets.get(identity),
                    day,
                )
            else:
                # an untouched position past settlement confirms legs that net out
                released = self._settled_round_trip(flows, day)
                if released and self._position_moves_while_legs_settle(
                    upcoming_snapshots or {},
                    identity,
                    current_assets.get(identity),
                    day,
                    max(flow.moment.date() for flow in released),
                ):
                    released = []
            if not released:
                continue
            for flow in released:
                self._record_flow(
                    flow,
                    identity,
                    period_flows,
                    contributions,
                    unreconciled_flows,
                    target_currency,
                    rates,
                    accrual_mode,
                    provenance,
                    excluded_flow_ids=excluded_flow_ids,
                )
            released_ids = {id(flow) for flow in released}
            flows[:] = [flow for flow in flows if id(flow) not in released_ids]
            if not flows:
                del pending_market_flows[identity]
                pending_market_anchors.pop(identity, None)
                continue
            anchor = pending_market_anchors.get(identity)
            if anchor is not None:
                # what is left has to reconcile against the position the booked
                # legs already moved, not against the original one
                pending_market_anchors[identity] = anchor + sum(
                    (
                        self._adjusted_quantity(flow, self._signed_flow_quantity(flow))
                        or Dezimal(0)
                    )
                    for flow in released
                )

    @staticmethod
    def _is_full_transfer_exit(
        flow: GainsFlow,
        previous: Optional[AssetValuation],
        transferred: dict[_AssetIdentity, tuple[Dezimal, Dezimal]],
        identity: _AssetIdentity,
    ) -> bool:
        if (
            flow.transaction_type not in _TRANSFER_OUT_TYPES
            or flow.quantity is None
            or previous is None
            or previous.quantity is None
        ):
            return False
        baseline, accumulated = transferred.get(
            identity, (previous.quantity, Dezimal(0))
        )
        # a re-observed position already nets off the earlier legs, so only legs
        # racing the same snapshot may be summed against it
        if baseline != previous.quantity:
            baseline, accumulated = previous.quantity, Dezimal(0)
        accumulated += flow.quantity
        transferred[identity] = (baseline, accumulated)
        return accumulated >= previous.quantity

    @staticmethod
    def _asset_portfolio_key(
        flow: GainsFlow,
    ) -> tuple[str, ProductType, str, str, Optional[UUID]]:
        return (
            flow.holder,
            flow.product_type,
            flow.asset_key,
            flow.currency,
            flow.wallet_id,
        )

    @classmethod
    def _inherit_transfer_portfolios(cls, flows: list[GainsFlow]) -> None:
        if not any(flow.portfolio_name for flow in flows):
            return
        related: dict[tuple[str, ProductType, str, str, Optional[UUID]], set[str]] = (
            defaultdict(set)
        )

        def remember(flow: GainsFlow) -> None:
            key = cls._asset_portfolio_key(flow)
            if flow.portfolio_name:
                related[key].add(flow.portfolio_name)
            related[key].update(flow.related_portfolios)

        def attach(flow: GainsFlow, portfolios: set[str]) -> bool:
            if not portfolios:
                return False
            changed = False
            existing = set(flow.related_portfolios)
            extra = portfolios - existing
            extra.discard(flow.portfolio_name)
            if extra:
                flow.related_portfolios = sorted(existing | extra)
                changed = True
            if not flow.portfolio_name and len(portfolios) == 1:
                flow.portfolio_name = next(iter(portfolios))
                changed = True
            remember(flow)
            return changed

        for flow in flows:
            remember(flow)

        for outgoing in flows:
            if outgoing.transaction_type not in _TRANSFER_OUT_TYPES:
                continue
            destinations: set[str] = set()
            if outgoing.portfolio_name:
                destinations.add(outgoing.portfolio_name)
            destinations.update(outgoing.related_portfolios)
            for incoming in flows:
                if incoming.transaction_type not in _TRANSFER_IN_TYPES:
                    continue
                if not incoming.portfolio_name:
                    continue
                max_days = 1 if incoming.transaction_type == TxType.SWITCH_TO else 7
                if (
                    incoming.holder == outgoing.holder
                    and incoming.product_type == outgoing.product_type
                    and incoming.currency == outgoing.currency
                    and incoming.wallet_id == outgoing.wallet_id
                    and incoming.asset_key != outgoing.asset_key
                    and abs((incoming.moment.date() - outgoing.moment.date()).days)
                    <= max_days
                ):
                    destinations.add(incoming.portfolio_name)
            attach(outgoing, destinations)

        changed = True
        while changed:
            changed = False
            for flow in flows:
                inherited = related.get(cls._asset_portfolio_key(flow), set())
                if inherited and attach(flow, inherited):
                    changed = True

    @staticmethod
    def _normalized_asset_name(name: Optional[str]) -> Optional[str]:
        if not name:
            return None
        return " ".join(name.upper().split()) or None

    @staticmethod
    def _position_quantity_totals(
        flows: list[GainsFlow],
    ) -> tuple[Optional[Dezimal], Optional[Dezimal]]:
        inflow = Dezimal(0)
        outflow = Dezimal(0)
        for flow in flows:
            if flow.transaction_type not in _POSITION_CHANGING_TYPES:
                continue
            if flow.quantity is None:
                return None, None
            if flow.transaction_type in _INFLOW_TYPES:
                inflow += flow.quantity
            else:
                outflow += flow.quantity
        return inflow, outflow

    @classmethod
    def _apply_asset_continuations(cls, flows: list[GainsFlow]) -> None:
        """Merge books across an ISIN change (reverse split, renaming, merger).

        The broker reports the same instrument under a new ISIN with no opening
        purchase, leaving the old key's book open forever. Quantities are scaled
        onto the surviving key so the exit closes the whole position.
        """
        groups: dict[tuple, dict[str, list[GainsFlow]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for flow in flows:
            name = cls._normalized_asset_name(flow.name)
            if not name or not flow.asset_key:
                continue
            groups[
                (flow.holder, flow.product_type, flow.currency, flow.wallet_id, name)
            ][flow.asset_key].append(flow)

        for by_asset in groups.values():
            if len(by_asset) < 2:
                continue
            ordered = sorted(
                by_asset.items(),
                key=lambda item: min(flow.moment for flow in item[1]),
            )
            carried: list[GainsFlow] = []
            for index in range(len(ordered) - 1):
                old_flows = carried + ordered[index][1]
                new_key, new_flows = ordered[index + 1]
                carried = []
                if max(flow.moment for flow in old_flows) >= min(
                    flow.moment for flow in new_flows
                ):
                    continue
                old_in, old_out = cls._position_quantity_totals(old_flows)
                new_in, new_out = cls._position_quantity_totals(new_flows)
                if old_in is None or new_in is None:
                    continue
                # old book still open, new key never bought: same holding, new ISIN
                if (
                    old_in <= 0
                    or old_out != 0
                    or new_in != 0
                    or new_out is None
                    or new_out <= 0
                ):
                    continue
                ratio = new_out / old_in
                for flow in old_flows:
                    flow.asset_key = new_key
                    if ratio != 1 and flow.quantity is not None:
                        flow.quantity = flow.quantity * ratio
                carried = old_flows

    @classmethod
    def _orphan_income_flow_ids(
        cls,
        flows: list[GainsFlow],
        snapshots: list[AssetSnapshot],
    ) -> set[int]:
        """Income booked before the position was ever seen has no basis behind it."""
        established: dict[tuple[str, ProductType, str, str, str], date] = {}

        def record(key, day: date) -> None:
            if day < established.get(key, date.max):
                established[key] = day

        for snapshot in snapshots:
            snapshot_day = snapshot.moment.date()
            for valuation in snapshot.valuations:
                record(
                    cls._identity_key(
                        cls._valuation_identity(snapshot.holder, valuation)
                    ),
                    snapshot_day,
                )
        for flow in flows:
            if flow.transaction_type in _INFLOW_TYPES:
                record(cls._identity_key(cls._flow_identity(flow)), flow.moment.date())

        orphans: set[int] = set()
        for flow in flows:
            if flow.transaction_type != TxType.DIVIDEND:
                continue
            if flow.product_type in _FIXED_INCOME_TYPES:
                continue
            first = established.get(cls._identity_key(cls._flow_identity(flow)))
            if first is None or flow.moment.date() < first:
                orphans.add(id(flow))
        return orphans

    @classmethod
    def _replay_transfer_pairs(cls, flows: list[GainsFlow]) -> dict[int, GainsFlow]:
        """Pairs each transfer-in with its source leg, regardless of list order.
        Several can travel at once, so the closest amounts are paired first and
        the days only tell apart those that are the same, which arrive after they
        leave."""
        outgoing_flows = [
            flow for flow in flows if flow.transaction_type in _TRANSFER_OUT_TYPES
        ]
        candidates: list[tuple[Dezimal, bool, int, int, int]] = []
        for arrival, incoming in enumerate(flows):
            if incoming.transaction_type not in _TRANSFER_IN_TYPES:
                continue
            max_days = (
                _SWITCH_DAYS
                if incoming.transaction_type in {TxType.SWITCH_TO, TxType.SWAP_TO}
                else _TRANSFER_DAYS
            )
            for departure, outgoing in enumerate(outgoing_flows):
                if (
                    outgoing.holder != incoming.holder
                    or outgoing.product_type != incoming.product_type
                    or outgoing.currency != incoming.currency
                    or outgoing.wallet_id != incoming.wallet_id
                    or outgoing.asset_key == incoming.asset_key
                ):
                    continue
                gap = (incoming.moment.date() - outgoing.moment.date()).days
                if abs(gap) > max_days:
                    continue
                delta = abs(outgoing.amount - incoming.amount)
                reference = max(abs(outgoing.amount), abs(incoming.amount), Dezimal(1))
                if delta / reference > Dezimal("0.02"):
                    continue
                candidates.append(
                    (
                        round(delta / reference, 3),
                        gap < 0,
                        abs(gap),
                        arrival,
                        departure,
                    )
                )
        used: set[int] = set()
        pairs: dict[int, GainsFlow] = {}
        for *_, arrival, departure in sorted(candidates):
            incoming, outgoing = flows[arrival], outgoing_flows[departure]
            if id(incoming) in pairs or id(outgoing) in used:
                continue
            used.add(id(outgoing))
            pairs[id(incoming)] = outgoing
        return pairs

    @staticmethod
    def _internal_transfer_flow_ids(transfer_pairs: dict[int, GainsFlow]) -> set[int]:
        matched_ids: set[int] = set()
        for incoming_id, outgoing in transfer_pairs.items():
            matched_ids.add(incoming_id)
            matched_ids.add(id(outgoing))
        return matched_ids

    def _detect_fund_transfers(
        self,
        snapshots: list[AssetSnapshot],
        flows: list[GainsFlow],
    ) -> tuple[
        dict[tuple[str, ProductType, str, str, str], Dezimal],
        set[tuple[str, ProductType, str, str, str]],
    ]:
        fund_flow_keys = {
            (flow.holder, flow.asset_key)
            for flow in flows
            if flow.product_type == ProductType.FUND
        }
        by_holder: dict[str, list[AssetSnapshot]] = defaultdict(list)
        for snapshot in snapshots:
            by_holder[snapshot.holder].append(snapshot)

        carried: dict[tuple[str, ProductType, str, str, str], Dezimal] = {}
        sources: set[tuple[str, ProductType, str, str, str]] = set()
        for holder_snapshots in by_holder.values():
            holder_snapshots.sort(key=lambda snapshot: snapshot.moment)
            previous: Optional[dict] = None
            for snapshot in holder_snapshots:
                funds = {
                    valuation.asset_key: valuation
                    for valuation in snapshot.valuations
                    if valuation.product_type == ProductType.FUND
                }
                if previous:
                    for asset_key, valuation in funds.items():
                        if asset_key in previous:
                            continue
                        if (snapshot.holder, asset_key) in fund_flow_keys:
                            continue
                        target_key = self._identity_key(
                            self._valuation_identity(snapshot.holder, valuation)
                        )
                        if target_key in carried:
                            continue
                        match = self._match_vanished_fund(
                            previous, funds, valuation, snapshot.holder, fund_flow_keys
                        )
                        if match is not None:
                            source_key, source_cost = match
                            effective_cost = carried.get(source_key, source_cost)
                            carried[target_key] = effective_cost
                            sources.add(source_key)
                previous = funds
        return carried, sources

    def _match_vanished_fund(
        self,
        previous: dict,
        current: dict,
        new_valuation: AssetValuation,
        holder: str,
        fund_flow_keys: set,
    ) -> Optional[tuple[tuple[str, ProductType, str, str, str], Dezimal]]:
        new_value = new_valuation.market_value
        if new_value is None or new_value <= 0:
            return None
        best_key = None
        best_cost: Optional[Dezimal] = None
        best_diff: Optional[Dezimal] = None
        for asset_key, old_valuation in previous.items():
            if asset_key in current:
                continue
            old_value = old_valuation.market_value
            old_cost = old_valuation.cost_basis
            if old_value is None or old_value <= 0 or old_cost is None:
                continue
            diff = abs(old_value - new_value) / new_value
            if diff > Dezimal("0.05"):
                continue
            if best_diff is None or diff < best_diff:
                best_key = self._identity_key(
                    self._valuation_identity(holder, old_valuation)
                )
                best_cost = old_cost
                best_diff = diff
        if best_key is None or best_cost is None:
            return None
        return best_key, best_cost

    @staticmethod
    def _resolve_transfer_transitions(
        transitions: list[_TransferTransition],
        current_assets: dict[_AssetIdentity, AssetValuation],
        exited_sources: set[_AssetIdentity],
    ) -> tuple[set[_AssetIdentity], set[_AssetIdentity]]:
        newly_suppressed: set[_AssetIdentity] = set()
        resolved_targets: set[_AssetIdentity] = set()
        for transition in transitions:
            if transition.resolved:
                continue
            target = current_assets.get(transition.target)
            if (
                target is not None
                and target.quantity is not None
                and target.quantity >= transition.target_required_quantity
            ):
                transition.resolved = True
                if transition.source in exited_sources:
                    newly_suppressed.add(transition.source)
                resolved_targets.add(transition.target)
        return newly_suppressed, resolved_targets

    def _opening_flow(
        self,
        valuation: AssetValuation,
        value: Dezimal,
        flows: list[GainsFlow],
        target_currency: str,
        rates,
        day: Optional[date] = None,
    ) -> tuple[Optional[Dezimal], Optional[GainsFlowProvenance]]:
        transaction_quantity, has_unquantified_trade, has_trade = (
            self._transaction_quantity(flows)
        )
        if valuation.quantity is not None and has_trade:
            if has_unquantified_trade:
                return None, None
            residual_quantity = valuation.quantity - transaction_quantity
            if residual_quantity == 0:
                return None, None
            unit_value = self._unit_value(
                valuation.quantity,
                value,
                Dezimal(0),
                Dezimal(0),
            )
            if unit_value is None:
                return None, None
            return residual_quantity * unit_value, GainsFlowProvenance.QUANTITY_RESIDUAL
        if has_trade:
            return None, None
        if valuation.cost_basis is not None:
            converted = self._converted_cost(valuation, target_currency, rates, day)
            if converted is None:
                return None, GainsFlowProvenance.UNKNOWN
            return converted, GainsFlowProvenance.OPENING_BASIS
        return value, GainsFlowProvenance.NET_CONTRIBUTION_FALLBACK

    @staticmethod
    def _unit_value(
        quantity: Dezimal,
        value: Dezimal,
        previous_quantity: Dezimal,
        previous_value: Dezimal,
    ) -> Optional[Dezimal]:
        if quantity != 0:
            return value / quantity
        if previous_quantity != 0:
            return previous_value / previous_quantity
        return None

    @staticmethod
    def _transaction_quantity(flows: list[GainsFlow]) -> tuple[Dezimal, bool, bool]:
        quantity = Dezimal(0)
        has_unquantified_trade = False
        has_trade = False
        for flow in flows:
            if flow.transaction_type not in _POSITION_CHANGING_TYPES:
                continue
            has_trade = True
            if flow.quantity is None:
                has_unquantified_trade = True
                continue
            if flow.transaction_type in _INFLOW_TYPES:
                quantity += flow.quantity
            else:
                quantity -= flow.quantity
        return quantity, has_unquantified_trade, has_trade

    def _valuation_value(
        self,
        identity: _AssetIdentity,
        valuation: AssetValuation,
        day: date,
        accrue_fixed_income: FixedIncomeAccrual,
        target_currency: str,
        rates,
        known_fixed_income_interest_payments: dict[_AssetIdentity, dict[date, Dezimal]],
        recognized_fixed_income_interest_days: dict[_AssetIdentity, set[date]],
        historic: _HistoricRates,
    ) -> Optional[Dezimal]:
        value = self._commodity_value(valuation, day, target_currency, rates, historic)
        if value is None or accrue_fixed_income == FixedIncomeAccrual.NONE:
            return value
        if valuation.product_type not in _FIXED_INCOME_TYPES:
            return value
        if valuation.interest_rate is None or valuation.start_date is None:
            return value
        interest = self._convert(
            self._accrued_interest(
                valuation,
                day,
                known_fixed_income_interest_payments.get(identity, {}),
                recognized_fixed_income_interest_days.get(identity, set()),
            ),
            valuation.currency,
            target_currency,
            rates,
            day,
        )
        return value + interest if interest is not None else None

    def _commodity_value(
        self,
        valuation: AssetValuation,
        day: date,
        target_currency: str,
        rates,
        historic: _HistoricRates,
    ) -> Optional[Dezimal]:
        if self._is_historically_revaluable(valuation):
            metal_rates = historic.get(valuation.commodity_type)
            if metal_rates is not None and (
                day < COMMODITY_HISTORIC_CUTOFF or valuation.priced_from_history
            ):
                ounces = to_troy_ounces(valuation.weight, valuation.weight_unit)
                native_currency = valuation.currency
                if native_currency and native_currency != target_currency:
                    price = metal_rates.price_at(day, native_currency)
                    if price is not None:
                        converted = self._convert(
                            ounces * price,
                            native_currency,
                            target_currency,
                            rates,
                            day,
                        )
                        if converted is not None:
                            return converted
                price = metal_rates.price_at(day, target_currency)
                if price is not None:
                    return ounces * price
                # neither currency is published: through euros at that day's rate
                price = metal_rates.price_at(day, FX_HISTORY_BASE)
                if price is not None:
                    converted = self._convert(
                        ounces * price, FX_HISTORY_BASE, target_currency, rates, day
                    )
                    if converted is not None:
                        return converted
        return self._convert(
            valuation.market_value, valuation.currency, target_currency, rates, day
        )

    @staticmethod
    def _accrued_interest(
        valuation: AssetValuation,
        day: date,
        known_interest_payments: dict[date, Dezimal],
        recognized_interest_payment_days: set[date],
    ) -> Dezimal:
        if day <= valuation.start_date:
            return Dezimal(0)

        payment_days = sorted(
            payment_day
            for payment_day in known_interest_payments
            if payment_day > valuation.start_date
        )
        if payment_days:
            paid_days = [
                payment_day
                for payment_day in payment_days
                if payment_day <= day
                and payment_day in recognized_interest_payment_days
            ]
            period_start = paid_days[-1] if paid_days else valuation.start_date
            next_payment_days = [
                payment_day
                for payment_day in payment_days
                if payment_day > period_start
            ]
            if next_payment_days:
                next_payment_day = next_payment_days[0]
                if next_payment_day <= day:
                    return known_interest_payments[next_payment_day]
                return (
                    known_interest_payments[next_payment_day]
                    * Dezimal((day - period_start).days)
                    / Dezimal((next_payment_day - period_start).days)
                )
            return GetGainsTimelineImpl._contractual_accrued_interest(
                valuation, day
            ) - GetGainsTimelineImpl._contractual_accrued_interest(
                valuation, period_start
            )

        return GetGainsTimelineImpl._contractual_accrued_interest(valuation, day)

    @staticmethod
    def _contractual_accrued_interest(valuation: AssetValuation, day: date) -> Dezimal:
        if day <= valuation.start_date:
            return Dezimal(0)

        principal = valuation.market_value
        maturity = valuation.maturity
        first_end = min(day, maturity) if maturity is not None else day
        interest = (
            principal
            * valuation.interest_rate
            * Dezimal((first_end - valuation.start_date).days)
            / Dezimal(365)
        )
        if maturity is None or day <= maturity:
            return interest

        extension_end = valuation.extended_maturity or maturity
        if extension_end > maturity:
            extended_end = min(day, extension_end)
            interest += (
                principal
                * (valuation.extended_interest_rate or valuation.interest_rate)
                * Dezimal((extended_end - maturity).days)
                / Dezimal(365)
            )
        if valuation.late_interest_rate is not None and day > extension_end:
            interest += (
                principal
                * valuation.late_interest_rate
                * Dezimal((day - extension_end).days)
                / Dezimal(365)
            )
        return interest

    @staticmethod
    def _known_fixed_income_interest_payments(
        flows: list[GainsFlow], accrual_mode: FixedIncomeAccrual
    ) -> dict[_AssetIdentity, dict[date, Dezimal]]:
        interests: dict[_AssetIdentity, dict[date, Dezimal]] = defaultdict(dict)
        if accrual_mode == FixedIncomeAccrual.NONE:
            return interests
        for flow in flows:
            if (
                flow.product_type not in _FIXED_INCOME_TYPES
                or flow.transaction_type != TxType.INTEREST
            ):
                continue
            amount = flow.amount - flow.fees
            if accrual_mode == FixedIncomeAccrual.NET:
                amount = (
                    flow.net_amount
                    if flow.net_amount is not None
                    else amount - flow.retentions
                )
            identity = GetGainsTimelineImpl._flow_identity(flow)
            day = flow.moment.date()
            interests[identity][day] = interests[identity].get(day, Dezimal(0)) + amount
        return interests

    @staticmethod
    def _period_return(
        value: Dezimal, flow: Dezimal, previous_value: Dezimal
    ) -> Dezimal:
        denominator = previous_value + max(flow, Dezimal(0))
        if denominator <= 0:
            return Dezimal(0)
        return (value - min(flow, Dezimal(0))) / denominator - Dezimal(1)

    @staticmethod
    def _flatten(
        current: dict[str, dict[_AssetIdentity, AssetValuation]],
    ) -> dict[_AssetIdentity, AssetValuation]:
        return {
            identity: valuation
            for holder_assets in current.values()
            for identity, valuation in holder_assets.items()
        }

    @staticmethod
    def _sum_by_type(
        values: dict[_AssetIdentity, Dezimal],
    ) -> dict[ProductType, Dezimal]:
        by_holder: dict[tuple[str, ProductType], list[Dezimal]] = defaultdict(list)
        for identity, value in values.items():
            by_holder[identity[:2]].append(value)
        by_type: dict[ProductType, list[Dezimal]] = defaultdict(list)
        for (_, product_type), held in by_holder.items():
            by_type[product_type].append(sum_of(held))
        return {product_type: sum_of(held) for product_type, held in by_type.items()}

    @staticmethod
    def _transaction_cash(
        flow: GainsFlow,
        accrual_mode: FixedIncomeAccrual = FixedIncomeAccrual.NONE,
    ) -> Optional[Dezimal]:
        if flow.transaction_type == TxType.SPLIT:
            return -(flow.amount - flow.fees - flow.retentions)
        if flow.transaction_type == TxType.REWARD:
            # nothing is paid for it, so all it is worth is a gain
            return Dezimal(0)
        if flow.transaction_type in _INFLOW_TYPES:
            return flow.amount + flow.fees + flow.retentions
        if flow.transaction_type in _OUTFLOW_TYPES:
            if (
                flow.transaction_type == TxType.INTEREST
                and flow.product_type in _FIXED_INCOME_TYPES
                and accrual_mode == FixedIncomeAccrual.GROSS
            ):
                return -(flow.amount - flow.fees)
            return -(flow.amount - flow.fees - flow.retentions)
        return Dezimal(0)

    def _record_flow(
        self,
        flow: GainsFlow,
        identity: _AssetIdentity,
        period_flows: dict[_AssetIdentity, Dezimal],
        contributions: dict[_AssetIdentity, Dezimal],
        unreconciled_flows: dict[_AssetIdentity, list[GainsFlow]],
        target_currency: str,
        rates,
        accrual_mode: FixedIncomeAccrual,
        provenance: set[GainsFlowProvenance],
        orphan_sell_flow_ids: Optional[set[int]] = None,
        excluded_flow_ids: Optional[set[int]] = None,
    ):
        is_orphan_sell = (
            orphan_sell_flow_ids is not None and id(flow) in orphan_sell_flow_ids
        ) or (excluded_flow_ids is not None and id(flow) in excluded_flow_ids)
        cash = self._transaction_cash(flow, accrual_mode)
        if cash not in (None, Dezimal(0)) and not is_orphan_sell:
            converted = self._convert(
                cash, flow.currency, target_currency, rates, flow.moment.date()
            )
            if converted is not None:
                period_flows[identity] += converted
                contributions[identity] += converted
                provenance.add(GainsFlowProvenance.ACTIVITY)
            else:
                provenance.add(GainsFlowProvenance.UNKNOWN)
        fee_cost = self._fee_cost(flow)
        if fee_cost != 0 and not is_orphan_sell:
            converted_fee = self._convert(
                fee_cost, flow.currency, target_currency, rates, flow.moment.date()
            )
            if converted_fee is not None:
                contributions[identity] += converted_fee
        unreconciled_flows[identity].append(flow)

    def _record_ready_fixed_income_flows(
        self,
        pending_flows: dict[_AssetIdentity, list[GainsFlow]],
        current_assets: dict[_AssetIdentity, AssetValuation],
        period_flows: dict[_AssetIdentity, Dezimal],
        contributions: dict[_AssetIdentity, Dezimal],
        unreconciled_flows: dict[_AssetIdentity, list[GainsFlow]],
        previous_assets: dict[_AssetIdentity, AssetValuation],
        observed_assets: set[_AssetIdentity],
        target_currency: str,
        rates,
        accrual_mode: FixedIncomeAccrual,
        provenance: set[GainsFlowProvenance],
        day: date,
        settled: Collection[_AssetIdentity] = (),
    ) -> list[GainsFlow]:
        recorded_flows: list[GainsFlow] = []
        for identity, flows in list(pending_flows.items()):
            unseen = [flow for flow in flows if flow.shown_on is None]
            ready_flows = [
                flow
                for flow in flows
                if flow.shown_on is not None and flow.shown_on <= day
            ]
            if unseen:
                ready_flows += self._reflected_fixed_income_flows(
                    unseen,
                    previous_assets.get(identity),
                    current_assets.get(identity),
                    is_settled=identity in settled,
                    is_observed=identity in observed_assets,
                )
            if not ready_flows:
                continue
            for flow in ready_flows:
                self._record_flow(
                    flow,
                    identity,
                    period_flows,
                    contributions,
                    unreconciled_flows,
                    target_currency,
                    rates,
                    accrual_mode,
                    provenance,
                )
                recorded_flows.append(flow)
            remaining_flows = [flow for flow in flows if flow not in ready_flows]
            if remaining_flows:
                pending_flows[identity] = remaining_flows
            else:
                del pending_flows[identity]
        return recorded_flows

    def _reflected_fixed_income_flows(
        self,
        flows: list[GainsFlow],
        previous: Optional[AssetValuation],
        current: Optional[AssetValuation],
        *,
        is_settled: bool,
        is_observed: bool,
    ) -> list[GainsFlow]:
        """The flows that what is held of their asset already counts, if any."""
        has_repayment = any(
            flow.transaction_type in _PRINCIPAL_RETURN_TYPES for flow in flows
        )
        if current is None:
            # all of it had come back, only its last interest was left
            has_only_interest_left = (
                previous is not None and self._principal(previous) <= 0
            )
            if not (has_repayment or is_settled or has_only_interest_left):
                return []
            if not is_observed:
                return flows
            return [
                flow for flow in flows if flow.transaction_type != TxType.INVESTMENT
            ]
        if not has_repayment:
            return flows
        repayment_total = sum(
            (
                flow.amount
                for flow in flows
                if flow.transaction_type in _PRINCIPAL_RETURN_TYPES
            ),
            Dezimal(0),
        )
        # what was lent that same day may have come back before any save
        principal = self._principal(previous) + sum(
            (
                flow.amount
                for flow in flows
                if flow.transaction_type == TxType.INVESTMENT
            ),
            Dezimal(0),
        )
        principal_reduction = principal - self._principal(
            current if principal > 0 else None
        )
        if any(flow.transaction_type == TxType.SELL for flow in flows):
            # sold for more than it cost
            repayment_total = min(repayment_total, principal)
        if principal_reduction + Dezimal("0.01") >= repayment_total:
            return flows
        return []

    @staticmethod
    def _principal(valuation: Optional[AssetValuation]) -> Dezimal:
        if valuation is None:
            return Dezimal(0)
        if valuation.cost_basis is not None:
            return valuation.cost_basis
        return valuation.market_value

    @staticmethod
    def _has_unobserved_inflow(
        unreconciled_flows: dict[_AssetIdentity, list[GainsFlow]],
        pending_fixed_income_flows: dict[_AssetIdentity, list[GainsFlow]],
        since: Optional[date] = None,
    ) -> bool:
        return any(
            flow.transaction_type in _INFLOW_TYPES
            and (since is None or flow.moment.date() >= since)
            for flow_groups in (
                unreconciled_flows.values(),
                pending_fixed_income_flows.values(),
            )
            for flows in flow_groups
            for flow in flows
        )

    @staticmethod
    def _fee_cost(flow: GainsFlow) -> Dezimal:
        if flow.transaction_type == TxType.FEE:
            return flow.amount + flow.fees + flow.retentions
        return Dezimal(0)

    @staticmethod
    def _matches(
        product_type: ProductType,
        asset_key: str,
        filters: list[GainsAssetFilter],
        portfolio_name: Optional[str] = None,
        equity_type: Optional[EquityType] = None,
        wallet_id: Optional[UUID] = None,
        related_portfolios: Optional[list[str]] = None,
    ) -> bool:
        portfolios = set()
        if portfolio_name:
            portfolios.add(portfolio_name)
        if related_portfolios:
            portfolios.update(related_portfolios)
        return any(
            product_type == asset_filter.product_type
            and (
                not asset_filter.asset_keys
                or asset_key in asset_filter.asset_keys
                or (
                    # coins are followed by a key written always the same way
                    product_type == ProductType.CRYPTO
                    and asset_key.casefold()
                    in {key.casefold() for key in asset_filter.asset_keys}
                )
                or (
                    product_type == ProductType.COMMODITY
                    and (
                        # a metal group holds only the pieces already selected
                        _METAL_GROUP_SEPARATOR in asset_key
                        or any(
                            asset_key.startswith(f"{filter_key}:")
                            for filter_key in asset_filter.asset_keys
                        )
                    )
                )
            )
            and (
                not asset_filter.portfolio_names
                or bool(portfolios.intersection(asset_filter.portfolio_names))
            )
            and (
                not asset_filter.equity_types
                or equity_type in asset_filter.equity_types
            )
            and (not asset_filter.wallet_ids or wallet_id in asset_filter.wallet_ids)
            for asset_filter in filters
        )

    def _cache_key(
        self,
        query: GainsTimelineQuery,
        entity_ids: list[str],
        disconnected_ids: list[str],
        rates,
        as_of: date,
    ) -> str:
        assets = [
            ":".join(
                (
                    asset.product_type.value,
                    ",".join(sorted(asset.asset_keys)),
                    ",".join(sorted(asset.portfolio_names)),
                    ",".join(
                        sorted(equity_type.value for equity_type in asset.equity_types)
                    ),
                    ",".join(sorted(str(wallet_id) for wallet_id in asset.wallet_ids)),
                )
            )
            for asset in sorted(
                query.assets, key=lambda asset: asset.product_type.value
            )
        ]
        rate_parts = []
        for target_currency in sorted(rates):
            for source_currency in sorted(rates[target_currency]):
                rate_parts.append(
                    f"{target_currency}:{source_currency}:{rates[target_currency][source_currency]}"
                )
        raw = "|".join(
            [
                query.base_currency,
                ",".join(assets),
                ",".join(entity_ids),
                ",".join(disconnected_ids),
                query.accrue_fixed_income.value,
                query.calculation_mode.value,
                as_of.isoformat(),
                query.from_date.isoformat() if query.from_date else "",
                query.to_date.isoformat() if query.to_date else "",
                ",".join(rate_parts),
            ]
        )
        return hashlib.sha256(raw.encode()).hexdigest()

    def _slice(
        self, timeline: GainsTimeline, query: GainsTimelineQuery
    ) -> GainsTimeline:
        upper = min(
            query.to_date or date.max,
            datetime.now(tzlocal()).date() - timedelta(days=1),
        )
        points = [
            point
            for point in timeline.points
            if point.date <= upper
            and (query.from_date is None or point.date >= query.from_date)
        ]
        if not points:
            return GainsTimeline(
                currency=timeline.currency,
                method=timeline.method,
                basis=timeline.basis,
                quality=timeline.quality,
                basis_status=timeline.basis_status,
                xirr=timeline.xirr,
                annualized_xirr=timeline.annualized_xirr,
                opening_value=timeline.opening_value,
                warnings=timeline.warnings,
                not_applicable_reasons=timeline.not_applicable_reasons,
                observed_until=timeline.observed_until,
            )

        total_base = points[0].metrics.index
        bucket_bases = {
            product_type: metrics.index
            for product_type, metrics in points[0].breakdown.items()
        }
        rebased: list[GainsTimelinePoint] = []
        previous: Optional[GainsTimelinePoint] = None
        for point in points:
            if previous is not None and point.metrics is previous.metrics:
                metrics, breakdown = rebased[-1].metrics, rebased[-1].breakdown
            else:
                metrics = self._copy_metrics(point.metrics, total_base)
                breakdown = {
                    product_type: self._copy_metrics(
                        bucket, bucket_bases.setdefault(product_type, bucket.index)
                    )
                    for product_type, bucket in point.breakdown.items()
                }
            rebased.append(
                GainsTimelinePoint(
                    date=point.date,
                    metrics=metrics,
                    breakdown=breakdown,
                    estimated=point.estimated,
                )
            )
            previous = point
        return GainsTimeline(
            currency=timeline.currency,
            points=rebased,
            method=timeline.method,
            basis=timeline.basis,
            quality=timeline.quality,
            basis_status=timeline.basis_status,
            xirr=timeline.xirr,
            annualized_xirr=timeline.annualized_xirr,
            opening_value=timeline.opening_value,
            warnings=timeline.warnings,
            not_applicable_reasons=timeline.not_applicable_reasons,
            observed_until=timeline.observed_until,
        )

    @staticmethod
    def _copy_metrics(
        metrics: GainsMetrics, index_base: Optional[Dezimal]
    ) -> GainsMetrics:
        index = metrics.index
        if index is not None:
            index = (
                index * Dezimal(100) / index_base
                if index_base is not None and index_base != 0
                else Dezimal(100)
            )
        return GainsMetrics(
            value=metrics.value,
            cost_basis=metrics.cost_basis,
            net_contributions=metrics.net_contributions,
            gain=metrics.gain,
            period_return=metrics.period_return,
            index=index,
            net_return_flows=metrics.net_return_flows,
        )

    @staticmethod
    def _cost_currency(valuation: AssetValuation) -> str:
        return valuation.cost_currency or valuation.currency

    def _converted_cost(
        self,
        valuation: AssetValuation,
        target_currency: str,
        rates: CurrencyConverter,
        day: Optional[date] = None,
    ) -> Optional[Dezimal]:
        if valuation.cost_basis is None:
            return None
        return self._convert(
            valuation.cost_basis,
            self._cost_currency(valuation),
            target_currency,
            rates,
            day,
        )

    def _convert(
        self,
        value: Dezimal,
        source_currency: Optional[str],
        target_currency: str,
        rates: CurrencyConverter,
        day: Optional[date] = None,
    ) -> Optional[Dezimal]:
        converted = rates.convert(value, source_currency, target_currency, day)
        if converted is None:
            self._log.warning(
                "Missing exchange rate %s->%s for gains timeline",
                source_currency,
                target_currency,
            )
        return converted
