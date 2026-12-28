import asyncio
import hashlib
import logging
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Optional

from application.ports.entity_port import EntityPort
from application.ports.exchange_rate_storage import ExchangeRateStorage
from application.ports.historic_exchange_rate_provider import (
    HistoricExchangeRateProvider,
)
from application.ports.metal_price_history_provider import MetalPriceHistoryProvider
from application.ports.networth_timeline_port import NetworthTimelinePort
from application.ports.real_estate_port import RealEstatePort
from dateutil.tz import tzlocal
from domain.commodity import COMMODITY_HISTORIC_CUTOFF, CommodityType, to_troy_ounces
from domain.dezimal import Dezimal
from domain.exchange_rate import (
    FX_HISTORY_BASE,
    METAL_PRICE_CURRENCIES,
    CurrencyConverter,
    HistoricExchangeRates,
    HistoricMetalRates,
)
from domain.global_position import ProductType
from domain.networth_timeline import (
    REAL_ESTATE_BUCKET,
    REAL_ESTATE_RESIDENCE_BUCKET,
    HoldingValuation,
    NetworthTimeline,
    NetworthTimelinePoint,
    NetworthTimelineQuery,
    NetworthTimelineState,
    PositionSnapshot,
)
from domain.real_estate import RealEstate, RealEstateFlow, RealEstateFlowSubtype
from domain.use_cases.get_networth_timeline import GetNetworthTimeline

_DEBT_TYPES = {ProductType.CARD, ProductType.LOAN, ProductType.CREDIT}

_CALC_VERSION = "4"
# the metal prices pre-cutoff commodity snapshots are revalued with
# names the dataset and how it is applied, so memoized days are recomputed once
# when either changes
_METAL_DATASET = "metals-v1-held"

_HistoricRates = dict[CommodityType, Optional[HistoricMetalRates]]


class _PropertyModel:
    def __init__(
        self,
        purchase_date: date,
        value_breakpoints: list[tuple[date, Dezimal]],
        mortgages: list[dict],
        is_residence: bool,
    ):
        self.purchase_date = purchase_date
        self.value_breakpoints = value_breakpoints
        self.mortgages = mortgages
        self.is_residence = is_residence


class GetNetworthTimelineImpl(GetNetworthTimeline):
    RE_SERIES_CACHE_TTL_SECONDS = 60 * 60
    # how long a memo waiting for a metal close is left as it is: the metal
    # history is not looked for again more often than this either
    METAL_CLOSE_RETRY_SECONDS = 60 * 60

    def __init__(
        self,
        networth_timeline_port: NetworthTimelinePort,
        exchange_rate_storage: ExchangeRateStorage,
        entity_port: EntityPort,
        real_estate_port: RealEstatePort,
        metal_price_history_provider: MetalPriceHistoryProvider,
        historic_exchange_rate_provider: Optional[HistoricExchangeRateProvider] = None,
    ):
        self._port = networth_timeline_port
        self._historic_fx_provider = historic_exchange_rate_provider
        self._exchange_rate_storage = exchange_rate_storage
        self._entity_port = entity_port
        self._real_estate_port = real_estate_port
        self._metal_price_provider = metal_price_history_provider
        self._lock = asyncio.Lock()
        self._re_series_cache: Optional[
            tuple[str, float, list[tuple[date, dict[str, Dezimal]]]]
        ] = None
        # (signature, last computed day, when to look again) of a memo that
        # stops before days still waiting for their metal close
        self._awaiting_metal_close: Optional[tuple[str, date, float, tuple]] = None
        self._log = logging.getLogger(__name__)

    async def execute(self, query: NetworthTimelineQuery) -> NetworthTimeline:
        target_currency = query.base_currency
        disabled = await self._entity_port.get_disabled_entities()
        excluded_ids = sorted(str(e.id) for e in disabled)

        real_estate_list = await self._real_estate_port.get_all()
        mortgage_refs = self._collect_mortgage_refs(real_estate_list)

        rates = CurrencyConverter(await self._exchange_rate_storage.get())
        yesterday = datetime.now(tzlocal()).date() - timedelta(days=1)

        if not query.no_calculation and not self._lock.locked():
            async with self._lock:
                await self._compute_and_persist(
                    target_currency,
                    excluded_ids,
                    mortgage_refs,
                    rates,
                    yesterday,
                    query.recalculate,
                )

        memo_points = await self._port.get_points(None, query.to_date)
        re_series = await self._build_real_estate_series(
            real_estate_list, mortgage_refs, target_currency, rates
        )

        points = self._merge(
            memo_points, re_series, query.from_date, query.to_date, yesterday
        )
        return NetworthTimeline(currency=target_currency, points=points)

    # --- Memoized positions computation ---

    async def _compute_and_persist(
        self,
        target_currency: str,
        excluded_ids: list[str],
        mortgage_refs: set[str],
        rates: CurrencyConverter,
        yesterday: date,
        recalculate: bool = False,
    ):
        snapshots = await self._port.get_position_snapshots(excluded_ids)
        snapshots = [s for s in snapshots if s.moment.date() <= yesterday]

        state = await self._port.get_state()
        base_signature = self._signature(
            target_currency, excluded_ids, mortgage_refs, snapshots
        )
        historic_fx, fx_part, fx_currencies = await self._resolve_historic_fx(
            snapshots, mortgage_refs, target_currency
        )
        if fx_part:
            base_signature = f"{base_signature}|{fx_part}"
        rates = CurrencyConverter(rates.current, historic_fx)
        historic, historic_part = await self._resolve_historic_rates(
            snapshots, state, base_signature, yesterday, force=recalculate
        )
        if historic is None:
            return
        signature = (
            f"{base_signature}|{historic_part}" if historic_part else base_signature
        )
        wipe = recalculate or state.inputs_signature != signature
        last_computed = None if wipe else state.last_computed_date

        if not snapshots:
            if wipe:
                await self._port.persist(
                    [],
                    target_currency,
                    NetworthTimelineState(inputs_signature=signature),
                    wipe=True,
                )
            return

        commodity_days = self._commodity_days(snapshots, historic, yesterday)
        commodity_days |= self._fx_days(
            snapshots, mortgage_refs, target_currency, historic_fx, yesterday
        )
        max_day = max(s.moment.date() for s in snapshots)
        if commodity_days:
            max_day = max(max_day, max(commodity_days))
        if not wipe and last_computed is not None and last_computed >= max_day:
            return

        points_to_persist = self._carry_forward(
            snapshots,
            mortgage_refs,
            target_currency,
            rates,
            yesterday,
            historic,
            commodity_days,
            since=last_computed,
        )

        # Days valued before their reference rate or metal close was published
        # are not final, so the memo stops short of them and a later run
        # recomputes them.
        settled = (
            historic_fx.settled_until(fx_currencies)
            if historic_fx is not None
            else None
        )
        last_computed_date = max_day if settled is None else min(max_day, settled)
        metal_settled = self._metal_settled_until(snapshots, historic, yesterday)
        self._awaiting_metal_close = None
        if metal_settled is not None and metal_settled < last_computed_date:
            last_computed_date = metal_settled
            self._awaiting_metal_close = (
                signature,
                last_computed_date,
                time.monotonic() + self.METAL_CLOSE_RETRY_SECONDS,
                self._snapshots_seen(snapshots, yesterday),
            )
        await self._port.persist(
            points_to_persist,
            target_currency,
            NetworthTimelineState(
                inputs_signature=signature,
                last_computed_date=last_computed_date,
            ),
            wipe,
        )

    @staticmethod
    def _counted_holdings(
        snapshot: PositionSnapshot, mortgage_refs: set[str]
    ) -> list[HoldingValuation]:
        # A property-linked mortgage is already netted into real estate equity,
        # so it must not also be counted in the loan debt bucket.
        return [
            holding
            for holding in snapshot.holdings
            if not (
                holding.product_type == ProductType.LOAN
                and holding.loan_ref
                and holding.loan_ref in mortgage_refs
            )
        ]

    def _snapshot_breakdown(
        self,
        snapshot: PositionSnapshot,
        mortgage_refs: set[str],
        target_currency: str,
        historic: _HistoricRates,
    ) -> tuple[dict[str, Dezimal], dict[tuple[str, str], Dezimal]]:
        """Splits a snapshot into the amounts already in the target currency and
        the signed foreign sums per bucket and currency, which are converted
        with each day's rate."""
        breakdown: dict[str, Dezimal] = {}
        foreign: dict[tuple[str, str], Dezimal] = {}
        for holding in self._counted_holdings(snapshot, mortgage_refs):
            # Revaluable commodities are valued per day from historic prices.
            if self._is_revaluable(holding, historic):
                continue
            amount = holding.amount
            if holding.product_type in _DEBT_TYPES:
                amount = -amount
            product_type = holding.product_type.value
            currency = holding.currency or target_currency
            if currency.upper() != target_currency.upper():
                key = (product_type, currency)
                foreign[key] = foreign.get(key, Dezimal(0)) + amount
                continue
            breakdown[product_type] = breakdown.get(product_type, Dezimal(0)) + amount
        return breakdown, foreign

    # --- Historic exchange rates ---

    def _foreign_currencies(
        self,
        snapshots: list[PositionSnapshot],
        mortgage_refs: set[str],
        target_currency: str,
    ) -> tuple[set[str], Optional[date]]:
        currencies: set[str] = set()
        first: Optional[date] = None
        target = target_currency.upper()
        for snapshot in snapshots:
            for holding in self._counted_holdings(snapshot, mortgage_refs):
                currency = (holding.currency or target).upper()
                if currency == target:
                    continue
                currencies.add(currency)
                day = snapshot.moment.date()
                if first is None or day < first:
                    first = day
        return currencies, first

    async def _resolve_historic_fx(
        self,
        snapshots: list[PositionSnapshot],
        mortgage_refs: set[str],
        target_currency: str,
    ) -> tuple[Optional[HistoricExchangeRates], str, set[str]]:
        currencies, _ = self._foreign_currencies(
            snapshots, mortgage_refs, target_currency
        )
        if (
            any(
                holding.product_type == ProductType.COMMODITY
                for snapshot in snapshots
                for holding in snapshot.holdings
            )
            and (currencies | {target_currency.upper()}) - METAL_PRICE_CURRENCIES
        ):
            # metals are priced in euros and dollars only
            currencies.add(FX_HISTORY_BASE)
        if not currencies or self._historic_fx_provider is None:
            return None, "", set()
        wanted = sorted((currencies | {target_currency.upper()}) - {FX_HISTORY_BASE})
        historic = None
        try:
            historic = await self._historic_fx_provider.get_historic_rates(set(wanted))
        except Exception:
            self._log.exception("Failed to load historic exchange rates")
        loaded = historic.series if historic is not None else {}
        part = "fx:" + ",".join(
            f"{currency}:{'present' if currency in loaded else 'missing'}"
            for currency in wanted
        )
        return historic, part, set(wanted)

    def _fx_days(
        self,
        snapshots: list[PositionSnapshot],
        mortgage_refs: set[str],
        target_currency: str,
        historic_fx: Optional[HistoricExchangeRates],
        yesterday: date,
    ) -> set[date]:
        """Days on which held foreign-currency amounts change value only because
        of the exchange rate, so net worth moves between snapshots."""
        if historic_fx is None or not historic_fx.series:
            return set()
        target = target_currency.upper()
        by_holder: dict[str, list[PositionSnapshot]] = defaultdict(list)
        for snapshot in snapshots:
            by_holder[snapshot.holder].append(snapshot)
        days: set[date] = set()
        for holder_snapshots in by_holder.values():
            holder_snapshots.sort(key=lambda snapshot: snapshot.moment)
            for index, snapshot in enumerate(holder_snapshots):
                currencies = {
                    (holding.currency or target).upper()
                    for holding in self._counted_holdings(snapshot, mortgage_refs)
                } - {target}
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
                        currencies | {target},
                        snapshot.moment.date(),
                        min(end, yesterday),
                    )
                )
        return days

    # --- Commodity revaluation from historic metal prices ---

    async def _resolve_historic_rates(
        self,
        snapshots: list[PositionSnapshot],
        state: NetworthTimelineState,
        base_signature: str,
        yesterday: date,
        force: bool = False,
    ) -> tuple[Optional[_HistoricRates], str]:
        """The metal histories the snapshots need and the memo tag naming them;
        None for the histories when the memo is to be left as it is."""
        types = sorted(
            {
                holding.commodity_type
                for snapshot in snapshots
                if snapshot.moment.date() < COMMODITY_HISTORIC_CUTOFF
                for holding in snapshot.holdings
                if holding.product_type == ProductType.COMMODITY
                and holding.commodity_type is not None
                and holding.weight is not None
                and holding.weight_unit is not None
            },
            key=lambda t: t.value,
        )
        if not types:
            return {}, ""

        # Once every pre-cutoff day is memoized with all datasets available,
        # the static historic data can add nothing new, so the fetch is skipped.
        # The tag names the dataset, so days memoized from another one are
        # recomputed once.
        complete_part = ",".join(f"{t.value}:{_METAL_DATASET}" for t in types)
        # a memo waiting for a metal close is left as it is for a while: the
        # history would most likely come back without it. Only while nothing
        # else changed: a new day or a new save is computed at once.
        awaiting = self._awaiting_metal_close
        if (
            not force
            and awaiting is not None
            and awaiting[0].startswith(f"{base_signature}|")
            and state.inputs_signature == awaiting[0]
            and state.last_computed_date == awaiting[1]
            and time.monotonic() < awaiting[2]
            and awaiting[3] == self._snapshots_seen(snapshots, yesterday)
        ):
            return None, complete_part
        upper = max(
            (end for _, end, _ in self._revaluation_windows(snapshots, yesterday)),
            default=yesterday,
        )
        if (
            not force
            and state.inputs_signature == f"{base_signature}|{complete_part}"
            and state.last_computed_date is not None
            and state.last_computed_date >= upper
        ):
            return {}, complete_part

        async def load(commodity_type: CommodityType) -> Optional[HistoricMetalRates]:
            try:
                return await self._metal_price_provider.get_price_history(
                    commodity_type
                )
            except Exception:
                self._log.exception("Failed to load the %s history", commodity_type)
                return None

        results = await asyncio.gather(*(load(t) for t in types))
        historic = dict(zip(types, results))
        part = ",".join(
            f"{t.value}:{_METAL_DATASET}"
            if r is not None and r.days
            else f"{t.value}:missing"
            for t, r in historic.items()
        )
        return historic, part

    @staticmethod
    def _snapshots_seen(snapshots: list[PositionSnapshot], yesterday: date) -> tuple:
        return (
            yesterday,
            len(snapshots),
            max((snapshot.moment for snapshot in snapshots), default=None),
        )

    @staticmethod
    def _is_revaluable(holding: HoldingValuation, historic: _HistoricRates) -> bool:
        return (
            holding.product_type == ProductType.COMMODITY
            and holding.commodity_type is not None
            and holding.weight is not None
            and holding.weight_unit is not None
            and historic.get(holding.commodity_type) is not None
        )

    @staticmethod
    def _revaluation_windows(
        snapshots: list[PositionSnapshot], yesterday: date
    ) -> list[tuple[date, date, PositionSnapshot]]:
        """Each snapshot saved before the cutoff with metal in it, and the days
        it is held: until its holder saves again."""
        by_holder: dict[str, list[PositionSnapshot]] = {}
        for snapshot in snapshots:
            by_holder.setdefault(snapshot.holder, []).append(snapshot)
        windows: list[tuple[date, date, PositionSnapshot]] = []
        for holder_snapshots in by_holder.values():
            holder_snapshots.sort(key=lambda snapshot: snapshot.moment)
            for index, snapshot in enumerate(holder_snapshots):
                start = snapshot.moment.date()
                if start >= COMMODITY_HISTORIC_CUTOFF or not any(
                    holding.product_type == ProductType.COMMODITY
                    and holding.commodity_type is not None
                    for holding in snapshot.holdings
                ):
                    continue
                end = yesterday
                if index + 1 < len(holder_snapshots):
                    end = min(
                        end,
                        holder_snapshots[index + 1].moment.date() - timedelta(days=1),
                    )
                if snapshot.holder_deleted_at is not None:
                    end = min(end, snapshot.holder_deleted_at - timedelta(days=1))
                if end >= start:
                    windows.append((start, end, snapshot))
        return windows

    def _metal_settled_until(
        self,
        snapshots: list[PositionSnapshot],
        historic: _HistoricRates,
        yesterday: date,
    ) -> Optional[date]:
        """The last day a snapshot saved before the cutoff is valued at a close
        that no longer changes, when it is held past it. A day after the
        latest close waits for its own, except the weekend after it."""
        settled: Optional[date] = None
        for _, end, snapshot in self._revaluation_windows(snapshots, yesterday):
            for holding in snapshot.holdings:
                if not self._is_revaluable(holding, historic):
                    continue
                days = historic[holding.commodity_type].days
                if not days:
                    continue
                next_close = days[-1] + timedelta(days=1)
                while next_close.weekday() >= 5:
                    next_close += timedelta(days=1)
                until = next_close - timedelta(days=1)
                if end > until and (settled is None or until < settled):
                    settled = until
        return settled

    def _commodity_days(
        self,
        snapshots: list[PositionSnapshot],
        historic: _HistoricRates,
        yesterday: date,
    ) -> set[date]:
        days: set[date] = set()
        for start, end, snapshot in self._revaluation_windows(snapshots, yesterday):
            for commodity_type in {
                h.commodity_type
                for h in snapshot.holdings
                if self._is_revaluable(h, historic)
            }:
                days.update(
                    d for d in historic[commodity_type].days if start <= d <= end
                )
        return days

    def _commodity_value_at(
        self,
        holding: HoldingValuation,
        day: date,
        historic: _HistoricRates,
        target_currency: str,
        rates: CurrencyConverter,
        saved_before_cutoff: bool = False,
    ) -> Optional[Dezimal]:
        metal_rates = historic.get(holding.commodity_type)
        # a snapshot saved before the cutoff follows the prices while it is held
        if metal_rates is not None and (
            day < COMMODITY_HISTORIC_CUTOFF or saved_before_cutoff
        ):
            ounces = to_troy_ounces(holding.weight, holding.weight_unit)
            native = holding.currency
            if native and native != target_currency:
                price = metal_rates.price_at(day, native)
                if price is not None:
                    converted = self._convert(
                        ounces * price, native, target_currency, rates, day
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
            holding.amount,
            holding.currency or target_currency,
            target_currency,
            rates,
            day,
        )

    def _carry_forward(
        self,
        snapshots: list[PositionSnapshot],
        mortgage_refs: set[str],
        target_currency: str,
        rates: CurrencyConverter,
        yesterday: date,
        historic: _HistoricRates,
        commodity_days: set[date],
        since: Optional[date] = None,
    ) -> list[NetworthTimelinePoint]:
        """Builds the points after ``since`` (all of them when ``None``); earlier
        days only advance the holders' current snapshots."""
        # Filled lazily: an incremental run only prices the snapshots still
        # current after ``since``.
        breakdown_of: dict[
            int, tuple[dict[str, Dezimal], dict[tuple[str, str], Dezimal]]
        ] = {}
        revaluable_of: dict[int, list[HoldingValuation]] = {}

        by_day: dict[date, list[PositionSnapshot]] = defaultdict(list)
        for snapshot in snapshots:
            by_day[snapshot.moment.date()].append(snapshot)

        # Holder deletions become explicit breakpoints so the drop in net worth
        # is visible even on days without a snapshot (e.g. an account deleted
        # between two snapshots, or deleted and later re-added).
        first_day = min(by_day.keys())
        days = set(by_day.keys())
        for snapshot in snapshots:
            deleted_at = snapshot.holder_deleted_at
            if deleted_at is not None and first_day < deleted_at <= yesterday:
                days.add(deleted_at)
        # Historic metal price days densify the series so commodity values vary
        # daily even where no position snapshot exists.
        days.update(commodity_days)

        current: dict[str, PositionSnapshot] = {}
        points: list[NetworthTimelinePoint] = []
        for day in sorted(days):
            for snapshot in sorted(by_day.get(day, []), key=lambda s: s.moment):
                current[snapshot.holder] = snapshot
            if since is not None and day <= since:
                continue

            breakdown: dict[str, Dezimal] = {}
            for snapshot in current.values():
                # A soft-deleted holder stops contributing from its deletion day
                # onwards; its stale positions linger in the DB but no longer
                # represent owned assets.
                if (
                    snapshot.holder_deleted_at is not None
                    and day >= snapshot.holder_deleted_at
                ):
                    continue
                key = id(snapshot)
                if key not in breakdown_of:
                    breakdown_of[key] = self._snapshot_breakdown(
                        snapshot, mortgage_refs, target_currency, historic
                    )
                    revaluable_of[key] = [
                        h for h in snapshot.holdings if self._is_revaluable(h, historic)
                    ]
                base_breakdown, foreign = breakdown_of[key]
                for product_type, value in base_breakdown.items():
                    breakdown[product_type] = (
                        breakdown.get(product_type, Dezimal(0)) + value
                    )
                for (product_type, currency), amount in foreign.items():
                    value = self._convert(amount, currency, target_currency, rates, day)
                    if value is None:
                        continue
                    breakdown[product_type] = (
                        breakdown.get(product_type, Dezimal(0)) + value
                    )
                for holding in revaluable_of[key]:
                    value = self._commodity_value_at(
                        holding,
                        day,
                        historic,
                        target_currency,
                        rates,
                        snapshot.moment.date() < COMMODITY_HISTORIC_CUTOFF,
                    )
                    if value is None:
                        continue
                    key = holding.product_type.value
                    breakdown[key] = breakdown.get(key, Dezimal(0)) + value
            total = sum(breakdown.values(), Dezimal(0))
            points.append(
                NetworthTimelinePoint(date=day, total=total, breakdown=breakdown)
            )
        return points

    # --- Real estate (computed on the fly) ---

    async def _build_real_estate_series(
        self,
        real_estate_list: list[RealEstate],
        mortgage_refs: set[str],
        target_currency: str,
        rates: CurrencyConverter,
    ) -> list[tuple[date, dict[str, Dezimal]]]:
        if not real_estate_list:
            return []

        # The real estate series is not memoized in the database, so rebuilding
        # it (a mortgage valuation query plus breakpoint assembly) on every call
        # dominates the endpoint cost. It is independent of the requested date
        # range, so a single full series is cached and sliced per request. The
        # signature invalidates on real estate edits; the TTL refreshes the
        # parts sourced from the DB (mortgage valuation snapshots) and rates.
        signature = self._real_estate_cache_signature(
            real_estate_list, mortgage_refs, target_currency
        )
        now = time.monotonic()
        cached = self._re_series_cache
        if cached is not None and cached[0] == signature and cached[1] > now:
            return cached[2]

        series = await self._compute_real_estate_series(
            real_estate_list, mortgage_refs, target_currency, rates
        )
        self._re_series_cache = (
            signature,
            now + self.RE_SERIES_CACHE_TTL_SECONDS,
            series,
        )
        return series

    @staticmethod
    def _loan_currency(real_estate: RealEstate, flow: RealEstateFlow) -> str:
        payment = flow.periodic_flow
        return payment.currency if payment else real_estate.currency

    def _real_estate_cache_signature(
        self,
        real_estate_list: list[RealEstate],
        mortgage_refs: set[str],
        target_currency: str,
    ) -> str:
        parts = [target_currency, ",".join(sorted(mortgage_refs))]
        for real_estate in real_estate_list:
            flows: list[str] = []
            for flow in real_estate.flows:
                if flow.flow_subtype != RealEstateFlowSubtype.LOAN:
                    continue
                outstanding = getattr(flow.payload, "principal_outstanding", None)
                flows.append(
                    f"{flow.linked_loan_hash or ''}:"
                    f"{'' if outstanding is None else outstanding}:"
                    f"{self._loan_currency(real_estate, flow)}"
                )
            market_valuations = ";".join(
                sorted(
                    f"{valuation.date.isoformat()}:{valuation.amount}"
                    for valuation in real_estate.valuation_info.valuations
                    if valuation.market_value
                )
            )
            parts.append(
                "#".join(
                    [
                        str(getattr(real_estate, "id", None)),
                        real_estate.purchase_info.date.isoformat(),
                        str(real_estate.purchase_info.price),
                        str(real_estate.valuation_info.estimated_market_value),
                        market_valuations,
                        real_estate.currency,
                        "1" if real_estate.basic_info.is_residence else "0",
                        ";".join(sorted(flows)),
                    ]
                )
            )
        return hashlib.sha256("|".join(parts).encode()).hexdigest()

    async def _compute_real_estate_series(
        self,
        real_estate_list: list[RealEstate],
        mortgage_refs: set[str],
        target_currency: str,
        rates: CurrencyConverter,
    ) -> list[tuple[date, dict[str, Dezimal]]]:
        mortgage_valuations = await self._port.get_mortgage_valuations(
            sorted(mortgage_refs)
        )
        outstanding_by_ref: dict[str, list[tuple[date, Dezimal]]] = defaultdict(list)
        origination_by_ref: dict[str, date] = {}
        for valuation in mortgage_valuations:
            converted = self._convert(
                valuation.outstanding, valuation.currency, target_currency, rates
            )
            if converted is None:
                converted = Dezimal(0)
            outstanding_by_ref[valuation.loan_ref].append(
                (valuation.moment.date(), converted)
            )
            if valuation.origination and valuation.loan_ref not in origination_by_ref:
                origination_by_ref[valuation.loan_ref] = valuation.origination

        property_models: list[_PropertyModel] = []
        breakpoint_days: set[date] = set()
        for real_estate in real_estate_list:
            purchase_date = real_estate.purchase_info.date
            value_breakpoints = self._build_value_breakpoints(
                real_estate, target_currency, rates
            )
            for day, _ in value_breakpoints:
                breakpoint_days.add(day)
            breakpoint_days.add(purchase_date)

            mortgages = []
            for flow in real_estate.flows:
                if flow.flow_subtype != RealEstateFlowSubtype.LOAN:
                    continue
                loan_ref = flow.linked_loan_hash
                snaps = (
                    self._collapse_daily(outstanding_by_ref.get(loan_ref, []))
                    if loan_ref
                    else []
                )
                anchor = purchase_date
                origination = origination_by_ref.get(loan_ref) if loan_ref else None
                if origination and origination > anchor:
                    anchor = origination
                fallback_outstanding = None
                raw_outstanding = getattr(flow.payload, "principal_outstanding", None)
                if raw_outstanding is not None:
                    fallback_outstanding = self._convert(
                        raw_outstanding,
                        self._loan_currency(real_estate, flow),
                        target_currency,
                        rates,
                    )
                mortgages.append(
                    {
                        "snaps": snaps,
                        "anchor": anchor,
                        "fallback": fallback_outstanding,
                    }
                )
                for day, _ in snaps:
                    breakpoint_days.add(day)
                breakpoint_days.add(anchor)

            property_models.append(
                _PropertyModel(
                    purchase_date,
                    value_breakpoints,
                    mortgages,
                    bool(real_estate.basic_info.is_residence),
                )
            )

        if not breakpoint_days:
            return []

        series: list[tuple[date, dict[str, Dezimal]]] = []
        for day in sorted(breakpoint_days):
            buckets: dict[str, Dezimal] = {
                REAL_ESTATE_BUCKET: Dezimal(0),
                REAL_ESTATE_RESIDENCE_BUCKET: Dezimal(0),
            }
            for model in property_models:
                value = self._value_at(model.value_breakpoints, day)
                outstanding = Dezimal(0)
                for mortgage in model.mortgages:
                    outstanding += self._outstanding_at(mortgage, day)
                bucket = (
                    REAL_ESTATE_RESIDENCE_BUCKET
                    if model.is_residence
                    else REAL_ESTATE_BUCKET
                )
                buckets[bucket] += value - outstanding
            series.append((day, buckets))
        return series

    def _build_value_breakpoints(
        self,
        real_estate: RealEstate,
        target_currency: str,
        rates: CurrencyConverter,
    ) -> list[tuple[date, Dezimal]]:
        purchase_date = real_estate.purchase_info.date

        market_valuations = [
            valuation
            for valuation in real_estate.valuation_info.valuations
            if valuation.market_value
        ]

        if market_valuations:
            # The property is valued day by day from its market-value
            # valuations: the purchase price anchors the purchase date and each
            # marked valuation overrides the value from its own date onwards.
            purchase_value = self._convert(
                real_estate.purchase_info.price,
                real_estate.currency,
                target_currency,
                rates,
            )
            by_day: dict[date, Dezimal] = {
                purchase_date: purchase_value
                if purchase_value is not None
                else Dezimal(0)
            }
            for valuation in sorted(market_valuations, key=lambda v: v.date):
                converted = self._convert(
                    valuation.amount, real_estate.currency, target_currency, rates
                )
                if converted is None:
                    continue
                by_day[valuation.date] = converted
            return sorted(by_day.items())

        value = self._convert(
            real_estate.valuation_info.estimated_market_value,
            real_estate.currency,
            target_currency,
            rates,
        )
        if value is None:
            value = self._convert(
                real_estate.purchase_info.price,
                real_estate.currency,
                target_currency,
                rates,
            )
        return [(purchase_date, value if value is not None else Dezimal(0))]

    @staticmethod
    def _value_at(breakpoints: list[tuple[date, Dezimal]], day: date) -> Dezimal:
        value = Dezimal(0)
        for break_day, break_value in breakpoints:
            if break_day <= day:
                value = break_value
            else:
                break
        return value

    @staticmethod
    def _outstanding_at(mortgage: dict, day: date) -> Dezimal:
        anchor = mortgage["anchor"]
        if day < anchor:
            return Dezimal(0)
        snaps = mortgage["snaps"]
        if not snaps:
            return (
                mortgage["fallback"] if mortgage["fallback"] is not None else Dezimal(0)
            )
        if day < snaps[0][0]:
            return snaps[0][1]
        value = snaps[0][1]
        for snap_day, snap_value in snaps:
            if snap_day <= day:
                value = snap_value
            else:
                break
        return value

    @staticmethod
    def _collapse_daily(
        rows: list[tuple[date, Dezimal]],
    ) -> list[tuple[date, Dezimal]]:
        by_day: dict[date, Dezimal] = {}
        for day, value in rows:
            by_day[day] = value
        return sorted(by_day.items())

    # --- Merge ---

    def _merge(
        self,
        memo_points: list[NetworthTimelinePoint],
        re_series: list[tuple[date, dict[str, Dezimal]]],
        from_date: Optional[date],
        to_date: Optional[date],
        yesterday: date,
    ) -> list[NetworthTimelinePoint]:
        upper = yesterday
        if to_date is not None and to_date < upper:
            upper = to_date

        memo_sorted = [p for p in memo_points if p.date <= upper]
        re_sorted = [(d, e) for (d, e) in re_series if d <= upper]

        day_set: set[date] = {p.date for p in memo_sorted}
        day_set.update(d for d, _ in re_sorted)
        if from_date is not None:
            day_set = {d for d in day_set if d >= from_date}
        output_days = sorted(day_set)
        if not output_days:
            return []

        points: list[NetworthTimelinePoint] = []
        memo_index = 0
        re_index = 0
        current_memo: Optional[NetworthTimelinePoint] = None
        current_re: dict[str, Dezimal] = {}
        re_active = False
        for day in output_days:
            while memo_index < len(memo_sorted) and memo_sorted[memo_index].date <= day:
                current_memo = memo_sorted[memo_index]
                memo_index += 1
            while re_index < len(re_sorted) and re_sorted[re_index][0] <= day:
                current_re = re_sorted[re_index][1]
                re_index += 1
                re_active = True

            breakdown: dict[str, Dezimal] = (
                dict(current_memo.breakdown) if current_memo else {}
            )
            memo_total = current_memo.total if current_memo else Dezimal(0)
            re_total = Dezimal(0)
            if re_active:
                for bucket, amount in current_re.items():
                    breakdown[bucket] = amount
                    re_total += amount
            total = memo_total + re_total
            points.append(
                NetworthTimelinePoint(date=day, total=total, breakdown=breakdown)
            )
        return points

    # --- Helpers ---

    def _collect_mortgage_refs(self, real_estate_list: list[RealEstate]) -> set[str]:
        refs: set[str] = set()
        for real_estate in real_estate_list:
            for flow in real_estate.flows:
                if (
                    flow.flow_subtype == RealEstateFlowSubtype.LOAN
                    and flow.linked_loan_hash
                ):
                    refs.add(flow.linked_loan_hash)
        return refs

    @staticmethod
    def _signature(
        target_currency: str,
        excluded_ids: list[str],
        mortgage_refs: set[str],
        snapshots: list[PositionSnapshot],
    ) -> str:
        deleted_holders = sorted(
            f"{s.holder}:{s.holder_deleted_at.isoformat()}"
            for s in snapshots
            if s.holder_deleted_at is not None
        )
        raw = "|".join(
            [
                _CALC_VERSION,
                target_currency,
                ",".join(excluded_ids),
                ",".join(sorted(mortgage_refs)),
                ",".join(deleted_holders),
            ]
        )
        return hashlib.sha256(raw.encode()).hexdigest()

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
                "Missing exchange rate %s->%s for net worth timeline",
                source_currency,
                target_currency,
            )
        return converted
