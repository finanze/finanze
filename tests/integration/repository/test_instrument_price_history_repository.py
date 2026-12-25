import sqlite3
from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio

import application.use_cases.get_gains_timeline as gains_module
from application.use_cases.get_gains_timeline import GetGainsTimelineImpl
from application.use_cases.known_price_history import KnownPriceHistory
from domain.dezimal import Dezimal
from domain.instrument import InstrumentDataRequest, InstrumentType
from domain.instrument_history import InstrumentPricePoint, InstrumentSplit
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.instrument_history.instrument_price_history_repository import (
    InstrumentPriceHistorySQLRepository,
)

_SCHEMA = """
    CREATE TABLE sys_config (key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE instrument_price_history (
        id CHAR(36) PRIMARY KEY,
        instrument_key VARCHAR(255) NOT NULL,
        date DATE NOT NULL,
        price TEXT NOT NULL,
        currency CHAR(3) NOT NULL,
        source VARCHAR(64) NOT NULL,
        created_at TIMESTAMP NOT NULL,
        UNIQUE (instrument_key, date)
    );
    CREATE TABLE instrument_symbol_map (
        id CHAR(36) PRIMARY KEY,
        instrument_key VARCHAR(255) NOT NULL UNIQUE,
        symbol VARCHAR(64) NOT NULL,
        source VARCHAR(64) NOT NULL,
        resolved_at TIMESTAMP NOT NULL
    );
    CREATE TABLE instrument_price_gap (
        id CHAR(36) PRIMARY KEY,
        instrument_key VARCHAR(255) NOT NULL,
        gap_date DATE NOT NULL,
        UNIQUE (instrument_key, gap_date)
    );
    CREATE TABLE instrument_split_cache (
        id CHAR(36) PRIMARY KEY,
        instrument_key VARCHAR(255) NOT NULL,
        date DATE NOT NULL,
        ratio TEXT NOT NULL,
        UNIQUE (instrument_key, date)
    );
    CREATE TABLE instrument_split_checked (
        id CHAR(36) PRIMARY KEY,
        instrument_key VARCHAR(255) NOT NULL UNIQUE,
        checked_at TIMESTAMP NOT NULL,
        checked_from DATE,
        checked_to DATE
    );
    CREATE TABLE instrument_no_result (
        id CHAR(36) PRIMARY KEY,
        instrument_key VARCHAR(255) NOT NULL UNIQUE,
        marked_at TIMESTAMP NOT NULL
    );
"""


@pytest_asyncio.fixture
async def setup():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(_SCHEMA)
    yield InstrumentPriceHistorySQLRepository(DBClient(connection))
    connection.close()


@pytest_asyncio.fixture
async def connected():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(_SCHEMA)
    yield InstrumentPriceHistorySQLRepository(DBClient(connection)), connection
    connection.close()


@pytest.mark.asyncio
async def test_upsert_and_read_history(setup):
    repository = setup
    points = [
        InstrumentPricePoint(date=date(2025, 1, 1), price=Dezimal(100), currency="EUR"),
        InstrumentPricePoint(date=date(2025, 1, 2), price=Dezimal(101), currency="EUR"),
    ]

    await repository.upsert("IE00TEST", points, source="yfinance")
    stored = await repository.get_history(
        "IE00TEST", date(2025, 1, 1), date(2025, 1, 10)
    )

    assert [point.price for point in stored] == [Dezimal(100), Dezimal(101)]

    await repository.upsert(
        "IE00TEST",
        [
            InstrumentPricePoint(
                date=date(2025, 1, 1), price=Dezimal(102), currency="EUR"
            )
        ],
        source="yfinance",
    )
    stored = await repository.get_history(
        "IE00TEST", date(2025, 1, 1), date(2025, 1, 10)
    )
    assert stored[0].price == Dezimal(102)


@pytest.mark.asyncio
async def test_years_of_days_take_few_statements(connected):
    repository, connection = connected
    statements = []
    connection.set_trace_callback(statements.append)
    start = date(2024, 1, 1)
    days = [start + timedelta(days=offset) for offset in range(731)]
    points = [
        InstrumentPricePoint(date=day, price=Dezimal(position), currency="EUR")
        for position, day in enumerate(days)
    ]

    await repository.upsert("IE00TEST", points[:300], source="old")
    await repository.upsert("IE00TEST", points, source="yfinance")
    await repository.mark_empty_gap_days("IE00TEST", days[:150])
    await repository.mark_empty_gap_days("IE00TEST", days)

    assert sum(sql.startswith("INSERT") for sql in statements) < 25
    stored = await repository.get_history("IE00TEST", days[0], days[-1])
    assert [(p.date, p.price, p.source) for p in stored] == [
        (p.date, p.price, "yfinance") for p in points
    ]
    assert await repository.get_empty_gap_days("IE00TEST", days[0], days[-1]) == set(
        days
    )


@pytest.mark.asyncio
async def test_resolved_symbol_roundtrip(setup):
    repository = setup

    assert await repository.get_resolved_symbol("IE00TEST") is None

    await repository.save_resolved_symbol("IE00TEST", "IE00TEST.F", source="yfinance")
    assert await repository.get_resolved_symbol("IE00TEST") == (
        "IE00TEST.F",
        "yfinance",
    )

    await repository.save_resolved_symbol("IE00TEST", "IE00TEST.DE", source="yfinance")
    assert await repository.get_resolved_symbol("IE00TEST") == (
        "IE00TEST.DE",
        "yfinance",
    )


@pytest.mark.asyncio
async def test_splits_roundtrip(setup):
    from domain.instrument_history import InstrumentSplit

    repository = setup

    assert await repository.is_splits_checked("IE00TEST") is False
    assert await repository.get_splits("IE00TEST") == []

    await repository.save_splits(
        "IE00TEST", [InstrumentSplit(date=date(2025, 6, 19), ratio=Dezimal(10))]
    )
    await repository.mark_splits_checked("IE00TEST")

    assert await repository.is_splits_checked("IE00TEST") is True
    stored = await repository.get_splits("IE00TEST")
    assert stored[0].ratio == Dezimal(10)


@pytest.mark.asyncio
async def test_split_check_requires_coverage_of_requested_range(setup):
    repository = setup
    first_day = date(2025, 1, 1)
    last_day = date(2025, 12, 31)
    await repository.mark_splits_checked("IE00TEST")
    assert not await repository.is_splits_checked("IE00TEST", first_day, last_day)

    await repository.mark_splits_checked("IE00TEST", first_day, last_day)

    assert await repository.is_splits_checked("IE00TEST", first_day, last_day)
    assert await repository.is_splits_checked(
        "IE00TEST", date(2025, 2, 1), date(2025, 11, 30)
    )
    assert not await repository.is_splits_checked(
        "IE00TEST", date(2024, 12, 31), last_day
    )
    assert not await repository.is_splits_checked(
        "IE00TEST", first_day, date(2026, 1, 1)
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("first", "second", "covered", "uncovered"),
    [
        pytest.param(
            (date(2024, 1, 1), date(2025, 6, 30)),
            (date(2025, 1, 1), date(2025, 7, 31)),
            (date(2024, 1, 1), date(2025, 7, 31)),
            (date(2023, 12, 31), date(2025, 7, 31)),
            id="overlapping",
        ),
        pytest.param(
            (date(2024, 1, 1), date(2024, 12, 31)),
            (date(2025, 1, 1), date(2025, 7, 31)),
            (date(2024, 1, 1), date(2025, 7, 31)),
            (date(2024, 1, 1), date(2025, 8, 1)),
            id="adjacent",
        ),
        pytest.param(
            (date(2024, 1, 1), date(2025, 7, 31)),
            (date(2024, 6, 1), date(2025, 3, 31)),
            (date(2024, 1, 1), date(2025, 7, 31)),
            (date(2023, 12, 31), date(2025, 7, 31)),
            id="contained",
        ),
        pytest.param(
            (date(2025, 1, 1), date(2025, 7, 31)),
            (date(2024, 1, 1), date(2025, 7, 31)),
            (date(2024, 1, 1), date(2025, 7, 31)),
            (date(2023, 12, 31), date(2025, 7, 31)),
            id="wider",
        ),
    ],
)
async def test_split_check_keeps_contiguous_coverage(
    setup, first, second, covered, uncovered
):
    repository = setup

    await repository.mark_splits_checked("IE00TEST", *first)
    await repository.mark_splits_checked("IE00TEST", *second)

    assert await repository.is_splits_checked("IE00TEST", *covered)
    assert not await repository.is_splits_checked("IE00TEST", *uncovered)


@pytest.mark.asyncio
async def test_split_check_restarts_coverage_after_a_gap(setup):
    repository = setup

    await repository.mark_splits_checked(
        "IE00TEST", date(2024, 1, 1), date(2024, 6, 30)
    )
    await repository.mark_splits_checked(
        "IE00TEST", date(2025, 1, 1), date(2025, 7, 31)
    )

    assert not await repository.is_splits_checked(
        "IE00TEST", date(2024, 1, 1), date(2025, 7, 31)
    )
    assert await repository.is_splits_checked(
        "IE00TEST", date(2025, 1, 1), date(2025, 7, 31)
    )


@pytest.mark.asyncio
async def test_split_check_without_range_drops_recorded_coverage(setup):
    repository = setup

    await repository.mark_splits_checked(
        "IE00TEST", date(2024, 1, 1), date(2025, 7, 31)
    )
    await repository.mark_splits_checked("IE00TEST")

    assert await repository.is_splits_checked("IE00TEST")
    assert not await repository.is_splits_checked(
        "IE00TEST", date(2024, 1, 1), date(2025, 7, 31)
    )


@pytest.mark.asyncio
async def test_ranged_split_check_replaces_legacy_row(setup):
    repository = setup

    await repository.mark_splits_checked("IE00TEST")
    await repository.mark_splits_checked(
        "IE00TEST", date(2025, 1, 1), date(2025, 7, 31)
    )

    assert await repository.is_splits_checked(
        "IE00TEST", date(2025, 1, 1), date(2025, 7, 31)
    )
    assert not await repository.is_splits_checked(
        "IE00TEST", date(2024, 12, 31), date(2025, 7, 31)
    )


@pytest.mark.asyncio
async def test_split_checks_are_scoped_by_instrument(setup):
    repository = setup

    await repository.mark_splits_checked(
        "IE00TEST", date(2024, 1, 1), date(2025, 7, 31)
    )

    assert not await repository.is_splits_checked(
        "IE00OTHER", date(2024, 1, 1), date(2025, 7, 31)
    )


@pytest.mark.asyncio
async def test_split_check_expires_after_a_week(connected):
    repository, connection = connected
    await repository.mark_splits_checked(
        "IE00TEST", date(2024, 1, 1), date(2025, 7, 31)
    )

    connection.execute(
        "UPDATE instrument_split_checked SET checked_at = datetime('now', '-6 days')"
    )
    connection.commit()
    assert await repository.is_splits_checked(
        "IE00TEST", date(2024, 1, 1), date(2025, 7, 31)
    )

    connection.execute(
        "UPDATE instrument_split_checked SET checked_at = datetime('now', '-8 days')"
    )
    connection.commit()
    assert not await repository.is_splits_checked(
        "IE00TEST", date(2024, 1, 1), date(2025, 7, 31)
    )


@pytest.mark.asyncio
async def test_expired_split_check_keeps_older_coverage_once_refreshed(connected):
    repository, connection = connected
    await repository.mark_splits_checked(
        "IE00TEST", date(2024, 1, 1), date(2025, 7, 31)
    )
    connection.execute(
        "UPDATE instrument_split_checked SET checked_at = datetime('now', '-8 days')"
    )
    connection.commit()

    await repository.mark_splits_checked(
        "IE00TEST", date(2025, 6, 1), date(2025, 8, 15)
    )

    assert await repository.is_splits_checked(
        "IE00TEST", date(2024, 1, 1), date(2025, 8, 15)
    )


class _FrozenDatetime(datetime):
    frozen = date.today()

    @classmethod
    def now(cls, tz=None):
        moment = datetime(cls.frozen.year, cls.frozen.month, cls.frozen.day, 12)
        return moment.replace(tzinfo=tz)


def _freeze(monkeypatch, day):
    monkeypatch.setattr(
        gains_module,
        "datetime",
        type("FrozenDatetime", (_FrozenDatetime,), {"frozen": day}),
    )


def _split_use_case(repository, splits):
    provider = AsyncMock()
    provider.get_splits.return_value = splits
    return (
        GetGainsTimelineImpl(
            AsyncMock(), AsyncMock(), AsyncMock(), AsyncMock(), provider, repository
        ),
        provider,
    )


@pytest.mark.asyncio
async def test_gains_split_lookup_repeats_weekly(connected, monkeypatch):
    repository, connection = connected
    split = InstrumentSplit(date=date(2025, 6, 2), ratio=Dezimal(2))
    use_case, provider = _split_use_case(repository, [split])
    request = InstrumentDataRequest(type=InstrumentType.STOCK, ticker="ACME")
    windows = {"ACME": (date(2025, 1, 1), date(2025, 12, 31))}
    today = date.today()

    for offset in (0, 1, 3, 6):
        _freeze(monkeypatch, today + timedelta(days=offset))
        splits = await use_case._load_splits({"ACME": request}, windows)
        assert splits == {"ACME": {split.date: split.ratio}}
    assert provider.get_splits.await_count == 1

    connection.execute(
        "UPDATE instrument_split_checked SET checked_at = datetime('now', '-8 days')"
    )
    connection.commit()
    await use_case._load_splits({"ACME": request}, windows)

    assert provider.get_splits.await_count == 2


@pytest.mark.asyncio
async def test_gains_split_lookup_keeps_wide_coverage_after_narrow_refresh(
    connected, monkeypatch
):
    repository, connection = connected
    use_case, provider = _split_use_case(repository, [])
    request = InstrumentDataRequest(type=InstrumentType.STOCK, ticker="ACME")
    wide = {"ACME": (date(2024, 1, 1), date(2025, 12, 31))}
    narrow = {"ACME": (date(2025, 6, 1), date(2025, 12, 31))}
    _freeze(monkeypatch, date.today())

    await use_case._load_splits({"ACME": request}, wide)
    connection.execute(
        "UPDATE instrument_split_checked SET checked_at = datetime('now', '-8 days')"
    )
    connection.commit()
    await use_case._load_splits({"ACME": request}, narrow)
    await use_case._load_splits({"ACME": request}, wide)

    assert provider.get_splits.await_count == 2


@pytest.mark.asyncio
async def test_forgets_what_it_kept_before_a_split(connected):
    repository, connection = connected
    split_day = date(2025, 6, 10)
    days = [date(2025, 6, 6), date(2025, 6, 9), split_day]
    for key in ("STALE", "FRESH"):
        await repository.upsert(
            key,
            [
                InstrumentPricePoint(date=day, price=Dezimal(100), currency="EUR")
                for day in days
            ],
            source="yfinance",
        )
    connection.execute(
        "UPDATE instrument_price_history SET created_at = '2025-06-11T09:00:00'"
    )
    connection.execute(
        "UPDATE instrument_price_history SET created_at = '2025-06-10T18:00:00' "
        "WHERE instrument_key = 'STALE' AND date = '2025-06-09'"
    )
    connection.commit()

    async def kept(key):
        await repository.forget_prices_before_split(key, split_day)
        points = await repository.get_history(key, days[0], days[-1])
        return [point.date for point in points]

    # no hole is left in the middle, which would not be asked for again
    assert await kept("STALE") == [split_day]
    assert await kept("FRESH") == days


_DAYS = [date(2025, 1, 1) + timedelta(days=offset) for offset in range(12)]


def _closes(*prices, currency="EUR"):
    return [
        InstrumentPricePoint(date=day, price=Dezimal(price), currency=currency)
        for day, price in zip(_DAYS[2:], prices)
    ]


async def _all_answers(history, key):
    ranges = [(_DAYS[0], _DAYS[-1]), (_DAYS[3], _DAYS[4]), (_DAYS[-1], _DAYS[-1])]
    return [
        *[await history.get_history(key, *days) for days in ranges],
        *[await history.get_empty_gap_days(key, *days) for days in ranges],
        *[await history.is_splits_checked(key, *days) for days in ranges],
        await history.is_splits_checked(key),
        await history.is_splits_checked(key, None, _DAYS[4]),
        await history.is_splits_checked(key, _DAYS[4]),
        await history.is_splits_checked(key, _DAYS[0]),
        await history.get_covered_range(key),
        await history.get_resolved_symbol(key),
        await history.get_splits(key),
        await history.is_no_result(key),
    ]


async def _fill(repository, connection):
    await repository.upsert("FULL", _closes("10.50", 11, 12), source="yfinance")
    await repository.upsert("FULL", _closes(10, 11, "12.25")[2:], source="other")
    await repository.mark_empty_gap_days("FULL", _DAYS[6:9])
    await repository.save_resolved_symbol("FULL", "FULL.MC", source="yfinance")
    await repository.save_splits(
        "FULL",
        [
            InstrumentSplit(date=_DAYS[8], ratio=Dezimal("0.5")),
            InstrumentSplit(date=_DAYS[3], ratio=Dezimal(2)),
        ],
    )
    await repository.mark_splits_checked("FULL", _DAYS[1], _DAYS[10])
    await repository.mark_splits_checked("LEGACY")
    await repository.mark_no_result("NOTHING")
    await repository.upsert("OLD", _closes(5), source="yfinance")
    await repository.mark_splits_checked("OLD", _DAYS[0], _DAYS[-1])
    connection.execute(
        "UPDATE instrument_split_checked SET checked_at = datetime('now', '-8 days') "
        "WHERE instrument_key = 'OLD'"
    )
    connection.commit()


_KEYS = ["FULL", "LEGACY", "OLD", "NOTHING", "NEVER SEEN"]


@pytest.mark.asyncio
async def test_what_is_known_at_once_answers_like_asking_one_by_one(connected):
    repository, connection = connected
    await _fill(repository, connection)
    one_by_one = {key: await _all_answers(repository, key) for key in _KEYS}
    assert len(one_by_one["FULL"][0]) == 3 and one_by_one["FULL"][-2]

    known = KnownPriceHistory(repository, await repository.get_known(_KEYS))
    statements = []
    connection.set_trace_callback(statements.append)

    assert {key: await _all_answers(known, key) for key in _KEYS} == one_by_one
    assert statements == []
    # and what was not read at once is still asked
    others = KnownPriceHistory(repository, await repository.get_known(_KEYS[1:]))
    assert await _all_answers(others, "FULL") == one_by_one["FULL"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "write",
    [
        lambda history, key: history.upsert(key, _closes(7, 8), source="yfinance"),
        lambda history, key: history.save_resolved_symbol(key, "NEW", source="other"),
        lambda history, key: history.save_splits(
            key, [InstrumentSplit(date=_DAYS[5], ratio=Dezimal(3))]
        ),
        lambda history, key: history.forget_prices_before_split(key, _DAYS[4]),
        lambda history, key: history.mark_splits_checked(key, _DAYS[0], _DAYS[-1]),
        lambda history, key: history.mark_empty_gap_days(key, _DAYS[:2]),
        lambda history, key: history.mark_no_result(key),
    ],
    ids=[
        "prices",
        "symbol",
        "splits",
        "forget",
        "splits checked",
        "empty days",
        "no result",
    ],
)
async def test_what_is_known_follows_what_is_written(connected, write):
    repository, connection = connected
    await _fill(repository, connection)
    connection.execute(
        "UPDATE instrument_price_history SET created_at = '2025-01-01T00:00:00'"
    )
    connection.commit()
    known = KnownPriceHistory(repository, await repository.get_known(_KEYS))

    for key in _KEYS:
        before = await _all_answers(repository, key)
        await write(known, key)
        after = await _all_answers(repository, key)
        assert await _all_answers(known, key) == after
        if key == "FULL":
            assert after != before


@pytest.mark.asyncio
async def test_many_instruments_are_known_in_few_queries(connected):
    repository, connection = connected
    keys = [f"KEY {number}" for number in range(1100)]
    for position in (0, 499, 500, 1099):
        await repository.upsert(keys[position], _closes(position), source="yfinance")
    statements = []
    connection.set_trace_callback(statements.append)

    known = await repository.get_known(keys)

    assert len(statements) == 18
    assert list(known) == keys
    assert {
        key: [point.price for point in kept.points]
        for key, kept in known.items()
        if kept.points
    } == {keys[position]: [Dezimal(position)] for position in (0, 499, 500, 1099)}
