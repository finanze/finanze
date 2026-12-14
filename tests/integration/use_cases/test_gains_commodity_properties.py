"""Properties of the commodity gains over random save sequences.

Each test draws seeded sequences of saves of hand-entered pieces (adds,
removals, renames, reweighs, date and cost edits, splits, merges,
replacements, empty saves, several edits per save, grams and ounces, keyed
and keyless rows) and checks one invariant on every one. Set
COMMODITY_PROPERTY_SEEDS to draw more."""

import os
import random
import sqlite3
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Optional
from uuid import uuid4

import pytest

from application.use_cases.get_gains_timeline import (
    _LotTerms,
    _METAL_WEIGHT_TOLERANCE,
    schedule_commodity_lots,
)
from domain.commodity import COMMODITY_HISTORIC_CUTOFF, CommodityType
from domain.dezimal import Dezimal
from domain.gains_timeline import GainsAssetFilter, GainsTimelineQuery
from domain.global_position import ProductType
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.gains_timeline.gains_timeline_repository import (
    GainsTimelineSQLRepository,
)
from tests.integration.use_cases.test_gains_timeline import (
    _METAL_DAYS,
    _SCHEMA,
    _metal_close,
    _metal_history,
    _use_case,
)

SEEDS = int(os.environ.get("COMMODITY_PROPERTY_SEEDS", "20"))
ENTITY = uuid4()
GRAMS_PER_OUNCE = Dezimal("31.1034768")
FIRST_PRICE = _METAL_DAYS[0]
METALS = ("GOLD", "SILVER")
ALL_OPS = (
    "add",
    "remove",
    "rename",
    "reweigh",
    "date",
    "cost",
    "split",
    "merge",
    "replace",
    "empty",
    "reorder",
)


@dataclass
class Piece:
    uid: int
    name: str
    metal: str
    ounces: Dezimal
    grams: bool
    cost: Optional[Dezimal]
    bought: Optional[date]


@dataclass
class Save:
    day: date
    pieces: list[Piece]
    # stable: each piece keeps its key; none: no keys; fresh: new keys
    keys: str = "stable"
    hour: int = 12
    # the day whose price the stored values are worth, the save day by default
    priced: Optional[date] = None


class Generator:
    def __init__(self, seed: int, ops=ALL_OPS, dated=0.5, metals=METALS):
        self.rnd = random.Random(seed)
        self.ops = ops
        self.dated = dated
        self.metals = metals
        self.uid = 0

    def _bought(self, day: date) -> Optional[date]:
        rnd = self.rnd
        if rnd.random() >= self.dated:
            return None
        if rnd.random() < 0.05:
            return FIRST_PRICE - timedelta(days=rnd.randint(1, 20))
        return FIRST_PRICE + timedelta(days=rnd.randrange((day - FIRST_PRICE).days))

    def _weight(self) -> tuple[Dezimal, bool]:
        if self.rnd.random() < 0.4:
            grams = Dezimal(self.rnd.choice(["10", "20", "50", "100", "250"]))
            return grams / GRAMS_PER_OUNCE, True
        return Dezimal(self.rnd.choice(["0.5", "1", "2", "5", "10"])), False

    def _cost(self, ounces: Dezimal) -> Optional[Dezimal]:
        if self.rnd.random() < 0.25:
            return None
        return round(ounces * Dezimal(self.rnd.randint(1500, 2600)), 2)

    def piece(self, day: date, metal=None, ounces=None, grams=None) -> Piece:
        self.uid += 1
        if ounces is None:
            ounces, grams = self._weight()
        return Piece(
            uid=self.uid,
            name=f"N{self.uid}",
            metal=metal or self.rnd.choice(self.metals),
            ounces=ounces,
            grams=bool(grams),
            cost=self._cost(ounces),
            bought=self._bought(day),
        )

    def apply(self, op: str, pieces: list[Piece], day: date) -> None:
        rnd = self.rnd
        if op == "add" or not pieces:
            pieces.append(self.piece(day))
            return
        index = rnd.randrange(len(pieces))
        target = pieces[index]
        if op == "remove":
            pieces.pop(index)
        elif op == "rename":
            self.uid += 1
            target.name = f"N{self.uid}"
        elif op == "reweigh":
            target.ounces, target.grams = self._weight()
        elif op == "date":
            target.bought = self._bought(day)
        elif op == "cost":
            target.cost = self._cost(target.ounces)
        elif op == "split":
            parts = rnd.randint(2, 5)
            pieces.pop(index)
            for _ in range(parts):
                pieces.append(
                    self.piece(day, target.metal, target.ounces / parts, target.grams)
                )
        elif op == "merge":
            others = [
                other
                for other in pieces
                if other is not target and other.metal == target.metal
            ]
            if others:
                other = rnd.choice(others)
                pieces.remove(target)
                pieces.remove(other)
                pieces.append(
                    self.piece(
                        day,
                        target.metal,
                        target.ounces + other.ounces,
                        target.grams and other.grams,
                    )
                )
        elif op == "replace":
            pieces[index] = self.piece(day, target.metal, target.ounces, target.grams)
        elif op == "empty":
            pieces.clear()
        elif op == "reorder":
            rnd.shuffle(pieces)

    def scenario(self, last_day: date = date(2026, 11, 30), saves=(2, 7)) -> list[Save]:
        rnd = self.rnd
        pieces: list[Piece] = []
        out: list[Save] = []
        day = date(2026, 3, 2) + timedelta(days=rnd.randrange(20))
        for index in range(rnd.randint(*saves)):
            if day > last_day:
                break
            edits = rnd.randint(1, 3) if index == 0 else rnd.choice([1, 1, 2, 3])
            for _ in range(edits):
                op = "add" if index == 0 else rnd.choice(self.ops)
                self.apply(op, pieces, day)
            out.append(Save(day, [replace(piece) for piece in pieces]))
            day += timedelta(days=rnd.randint(3, 25))
        return out


def _write(conn, saves: list[Save], keying: str = "keyed") -> None:
    """Stores the saves as the app does: a keyed save gives each piece kept
    from the previous save that row's key, or its id when it had none, and a
    new piece a new key."""
    previous: dict[int, str] = {}
    for save in saves:
        position_id = str(uuid4())
        conn.execute(
            "INSERT INTO global_positions (id, entity_id, date, source, entity_account_id) "
            "VALUES (?, ?, ?, 'REAL', NULL)",
            (position_id, str(ENTITY), f"{save.day}T{save.hour:02d}:00:00"),
        )
        stored: dict[int, str] = {}
        for piece in save.pieces:
            row_id = str(uuid4())
            if (
                save.keys == "none"
                or keying == "keyless"
                or (keying == "mixed" and piece.uid % 2)
            ):
                key = None
            elif save.keys == "fresh":
                key = str(uuid4())
            else:
                key = previous.get(piece.uid) or str(uuid4())
            stored[piece.uid] = key or row_id
            amount = piece.ounces * GRAMS_PER_OUNCE if piece.grams else piece.ounces
            conn.execute(
                "INSERT INTO commodity_positions "
                "(id, global_position_id, name, type, currency, market_value, amount, "
                "unit, initial_investment, purchase_date, piece_key) "
                "VALUES (?, ?, ?, ?, 'EUR', ?, ?, ?, ?, ?, ?)",
                (
                    row_id,
                    position_id,
                    piece.name,
                    piece.metal,
                    str(round(piece.ounces * _metal_close(save.priced or save.day), 2)),
                    str(amount),
                    "GRAM" if piece.grams else "TROY_OUNCE",
                    str(piece.cost) if piece.cost is not None else None,
                    piece.bought.isoformat() if piece.bought else None,
                    key,
                ),
            )
        previous = stored
    conn.commit()


async def _timeline(saves: list[Save], keying="keyed", metal=None, **query):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    _write(conn, saves, keying)
    use_case = _use_case(
        GainsTimelineSQLRepository(DBClient(conn)),
        metal=_metal_history(types=(CommodityType.GOLD, CommodityType.SILVER)),
    )
    timeline = await use_case.execute(
        GainsTimelineQuery(
            assets=[
                GainsAssetFilter(
                    product_type=ProductType.COMMODITY,
                    asset_keys=[metal] if metal else [],
                )
            ],
            entities=[ENTITY],
            **query,
        )
    )
    conn.close()
    return timeline


def _r(value, digits=6):
    return round(value, digits) if value is not None else None


def _points(timeline):
    return [
        (
            point.date,
            _r(point.metrics.value),
            _r(point.metrics.net_contributions),
            _r(point.metrics.index, 9),
            _r(point.metrics.net_return_flows),
        )
        for point in timeline.points
    ], timeline.quality


def _held(saves: list[Save], day: date, metal: str) -> Dezimal:
    latest = None
    for save in saves:
        if save.day <= day:
            latest = save
    if latest is None:
        return Dezimal(0)
    return sum(
        (piece.ounces for piece in latest.pieces if piece.metal == metal), Dezimal(0)
    )


def _seeds(offset: int):
    return range(offset * 100_000, offset * 100_000 + SEEDS)


EPSILON = Dezimal("0.000001")


@pytest.mark.asyncio
async def test_weight_is_saved_plus_carried_and_never_more_than_entered():
    """1. From the first save on, a metal's weight is what the latest save
    holds plus weight carried back from later saves; before it, carried
    weight only. 2. A save hands over at most its net increase. 3. A save
    leaving the total unchanged books no flow."""
    checked_unchanged = 0
    for seed in _seeds(1):
        generator = Generator(seed)
        saves = generator.scenario(
            last_day=COMMODITY_HISTORIC_CUTOFF - timedelta(days=1)
        )
        keying = random.Random(seed).choice(["keyed", "keyless", "mixed"])
        save_days = {save.day: save for save in saves}
        for metal in METALS:
            if not any(piece.metal == metal for save in saves for piece in save.pieces):
                continue
            timeline = await _timeline(saves, keying, metal)
            by_day = {point.date: point.metrics for point in timeline.points}
            days = sorted(by_day)
            extra: dict[date, Dezimal] = {}
            for day in days:
                weight = by_day[day].value / _metal_close(day)
                extra[day] = weight - _held(saves, day, metal)
                assert extra[day] >= -EPSILON, (seed, metal, day, extra[day])
                if day >= saves[-1].day:
                    assert abs(extra[day]) <= EPSILON, (seed, metal, day)
            for before, day in zip(days, days[1:]):
                drop = extra[before] - extra[day]
                if day in save_days:
                    increase = _held(saves, day, metal) - _held(saves, before, metal)
                    assert drop <= max(increase, Dezimal(0)) + EPSILON, (
                        seed,
                        metal,
                        day,
                    )
                    near_purchase = any(
                        piece.bought is not None
                        and piece.metal == metal
                        and day - timedelta(days=3) <= piece.bought <= day
                        for save in saves
                        for piece in save.pieces
                    )
                    if abs(increase) <= _METAL_WEIGHT_TOLERANCE and not near_purchase:
                        checked_unchanged += 1
                        assert (
                            by_day[day].net_return_flows
                            == by_day[before].net_return_flows
                        ), (seed, metal, day)
                        assert (
                            by_day[day].net_contributions
                            == by_day[before].net_contributions
                        ), (seed, metal, day)
                else:
                    # weight only ever arrives before a save, never leaves
                    assert drop <= EPSILON, (seed, metal, day)
    assert SEEDS < 5 or checked_unchanged > 0


def test_a_save_never_hands_over_more_than_its_increase():
    """2. On the schedule itself, over random saves and pieces."""
    for seed in _seeds(2):
        rnd = random.Random(seed)
        lineages = [f"p{index}" for index in range(rnd.randint(1, 6))]
        saves = []
        day = date(2026, 3, 2)
        for _ in range(rnd.randint(1, 8)):
            pieces = {
                lineage: (Dezimal(rnd.choice(["0.5", "1", "2", "3"])), None)
                for lineage in lineages
                if rnd.random() < 0.6
            }
            saves.append((day, pieces))
            day += timedelta(days=rnd.randint(1, 30))
        terms = {
            lineage: _LotTerms(
                weight=Dezimal(rnd.choice(["0.5", "1", "2", "3"])),
                cost=None,
                purchase_date=FIRST_PRICE + timedelta(days=rnd.randint(0, 200)),
                start=FIRST_PRICE + timedelta(days=rnd.randint(0, 200)),
            )
            for lineage in lineages
        }
        schedule = schedule_commodity_lots(
            saves, terms, {save_day for save_day, _ in saves}
        )
        previous = Dezimal(0)
        for save_day, pieces in saves:
            total = sum((weight for weight, _ in pieces.values()), Dezimal(0))
            carried = schedule.carried_into.get(save_day, Dezimal(0))
            assert carried <= max(total - previous, Dezimal(0)), (seed, save_day)
            previous = total
        for lot in schedule.carried:
            assert lot.start < lot.slot, seed
            assert lot.weight <= terms[lot.lineage].weight, seed


def _variant(saves: list[Save], change) -> list[Save]:
    return [
        replace(save, pieces=change([replace(piece) for piece in save.pieces]))
        for save in saves
    ]


@pytest.mark.asyncio
async def test_names_order_and_units_do_not_change_anything():
    """4. The same pieces under one shared name, under unique names, in any
    order, in grams or the equivalent ounces read the same."""
    for seed in _seeds(4):
        saves = Generator(seed).scenario()
        rnd = random.Random(seed)
        reference = _points(await _timeline(saves))

        def shared(pieces):
            for piece in pieces:
                piece.name = "Coin"
            return pieces

        def shuffled(pieces):
            random.Random(rnd.random()).shuffle(pieces)
            return pieces

        def units(pieces):
            for piece in pieces:
                piece.grams = not piece.grams
            return pieces

        for change in (shared, shuffled, units):
            assert _points(await _timeline(_variant(saves, change))) == reference, (
                seed,
                change.__name__,
            )


@pytest.mark.asyncio
async def test_saving_the_same_list_again_changes_nothing():
    """5. An identical list saved again, with its keys, without keys or with
    new ones, on a later day or later the same day, reads the same."""
    for seed in _seeds(5):
        saves = Generator(seed).scenario()
        rnd = random.Random(seed)
        keying = rnd.choice(["keyed", "keyless", "mixed"])
        reference = _points(await _timeline(saves, keying))
        index = rnd.randrange(len(saves))
        original = saves[index]
        for keys in ("stable", "none", "fresh"):
            for later_day in (False, True):
                day = original.day
                if later_day:
                    following = saves[index + 1].day if index + 1 < len(saves) else None
                    if following is not None and (following - day).days < 2:
                        continue
                    day = day + timedelta(days=1)
                    if day == COMMODITY_HISTORIC_CUTOFF:
                        # a save from the cutoff on keeps its stored value
                        continue
                again = Save(
                    day,
                    [replace(piece) for piece in original.pieces],
                    keys=keys,
                    hour=12 if later_day else 18,
                    priced=original.day,
                )
                resaved = saves[: index + 1] + [again] + saves[index + 1 :]
                points, quality = _points(await _timeline(resaved, keying))
                # a save after the last one may only extend the series by its day
                assert quality == reference[1], (seed, keys, later_day)
                assert points[: len(reference[0])] == reference[0], (
                    seed,
                    keys,
                    later_day,
                )
                assert all(point[0] <= day for point in points[len(reference[0]) :])


@pytest.mark.asyncio
async def test_without_dates_or_weight_changes_it_reads_as_before():
    """6. With no purchase date and no weight change, one piece per name:
    contributions are what the first save cost and the value is what each
    save holds, as before purchase dates existed."""
    for seed in _seeds(6):
        generator = Generator(seed, ops=("cost", "reorder"), dated=0)
        saves = generator.scenario()
        if seed % 3 == 0:
            saves[-1] = replace(saves[-1], keys="fresh")
        timeline = await _timeline(
            saves, random.Random(seed).choice(["keyed", "keyless"])
        )
        first = saves[0]
        # without a cost a piece contributes what it is worth when first saved:
        # its day's price before the cutoff, the stored value after it
        contributed = sum(
            (
                piece.cost
                if piece.cost is not None
                else piece.ounces * _metal_close(first.day)
                if first.day < COMMODITY_HISTORIC_CUTOFF
                else round(piece.ounces * _metal_close(first.day), 2)
                for piece in first.pieces
            ),
            Dezimal(0),
        )
        assert timeline.points[0].date == first.day, seed
        for point in timeline.points:
            latest = [save for save in saves if save.day <= point.date][-1]
            if latest.day < COMMODITY_HISTORIC_CUTOFF:
                value = sum(
                    (
                        piece.ounces * _metal_close(point.date)
                        for piece in latest.pieces
                    ),
                    Dezimal(0),
                )
            else:
                value = sum(
                    (
                        round(piece.ounces * _metal_close(latest.day), 2)
                        for piece in latest.pieces
                    ),
                    Dezimal(0),
                )
            assert _r(point.metrics.value) == _r(value), (seed, point.date)
            assert _r(point.metrics.net_contributions) == _r(contributed), (
                seed,
                point.date,
            )


@pytest.mark.asyncio
async def test_removing_a_dated_piece_keeps_its_history_and_sells_it():
    """7. A removed dated piece keeps the history carried back for it, and
    its weight is sold at what it is worth on the day it is removed."""
    checked = 0
    for seed in _seeds(7):
        generator = Generator(
            seed, ops=("add", "rename", "cost", "date", "reorder"), dated=0.8
        )
        saves = generator.scenario(
            last_day=COMMODITY_HISTORIC_CUTOFF - timedelta(days=30), saves=(1, 4)
        )
        last = saves[-1]
        first_seen = {}
        for save in saves:
            for piece in save.pieces:
                first_seen.setdefault(piece.uid, save.day)
        dated = [
            piece
            for piece in last.pieces
            if piece.bought is not None
            and FIRST_PRICE <= piece.bought < first_seen[piece.uid]
        ]
        if not dated:
            continue
        removed = random.Random(seed).choice(dated)
        day = last.day + timedelta(days=7)
        control = saves + [Save(day, [replace(piece) for piece in last.pieces])]
        removal = saves + [
            Save(
                day,
                [replace(piece) for piece in last.pieces if piece.uid != removed.uid],
            )
        ]
        kept = {
            point.date: point.metrics
            for point in (await _timeline(control, metal=removed.metal)).points
        }
        sold = {
            point.date: point.metrics
            for point in (await _timeline(removal, metal=removed.metal)).points
        }
        for point_day, metrics in kept.items():
            if point_day < day:
                assert sold[point_day] == metrics, (seed, point_day)
        before = day - timedelta(days=1)
        worth = removed.ounces * _metal_close(day)
        for field in ("net_return_flows", "net_contributions"):
            moved = getattr(sold[day], field) - getattr(sold[before], field)
            expected = getattr(kept[day], field) - getattr(kept[before], field) - worth
            assert _r(moved) == _r(expected), (seed, field)
        checked += 1
    assert SEEDS < 5 or checked > 0


@pytest.mark.asyncio
async def test_dated_costed_pieces_contribute_their_costs():
    """8. With every piece dated and costed and nothing removed, the
    contributions end at the sum of what the pieces cost."""
    for seed in _seeds(8):
        rnd = random.Random(seed)
        keyless = rnd.random() < 0.3
        ops = (
            ("add", "cost", "reorder")
            if keyless
            else ("add", "rename", "cost", "reorder")
        )
        generator = Generator(seed, ops=ops, dated=1)
        generator._cost = lambda ounces: round(
            ounces * Dezimal(rnd.randint(1500, 2600)), 2
        )
        saves = generator.scenario()
        for save in saves:
            for piece in save.pieces:
                piece.bought = max(piece.bought, FIRST_PRICE)
        timeline = await _timeline(saves, "keyless" if keyless else "keyed")
        total = sum((piece.cost for piece in saves[-1].pieces), Dezimal(0))
        assert _r(timeline.points[-1].metrics.net_contributions) == _r(total), seed


@pytest.mark.asyncio
async def test_a_range_reads_like_the_whole_history():
    """9. A bounded range has the whole history's value on each day, and the
    same index ratio and contribution change between any two of its days."""
    for seed in _seeds(9):
        saves = Generator(seed).scenario()
        rnd = random.Random(seed)
        keying = rnd.choice(["keyed", "keyless", "mixed"])
        whole = await _timeline(saves, keying)
        days = [point.date for point in whole.points]
        full = {point.date: point.metrics for point in whole.points}
        # a random start, and those just far enough after a save to leave it
        # and the saves before it out of what the range loads
        starts = {rnd.choice(days[1:]) if len(days) > 1 else days[0]}
        starts.update(
            start
            for save in saves
            for start in (save.day + timedelta(days=8), save.day + timedelta(days=9))
            if days[0] < start <= days[-1]
        )
        for start in sorted(starts):
            bounded = await _timeline(saves, keying, from_date=start)
            _assert_range_reads_like_the_whole(seed, start, bounded, full, days)


def _assert_range_reads_like_the_whole(seed, start, bounded, full, days):
    if not bounded.points:
        # nothing is held from the range's start on
        assert all(full[day].value == 0 for day in days if day >= start), seed
        return
    first = bounded.points[0]
    # a range opening while nothing is held starts once something is
    assert first.date >= start, seed
    for day in days:
        if start <= day < first.date:
            assert full[day].value == 0, (seed, day)
    start = first.date
    for point in bounded.points:
        reference = full[point.date]
        assert _r(point.metrics.value) == _r(reference.value), (seed, point.date)
        assert _r(
            point.metrics.net_contributions - first.metrics.net_contributions
        ) == _r(reference.net_contributions - full[start].net_contributions), (
            seed,
            point.date,
        )
        assert _r(point.metrics.index / first.metrics.index, 9) == _r(
            reference.index / full[start].index, 9
        ), (seed, point.date)
