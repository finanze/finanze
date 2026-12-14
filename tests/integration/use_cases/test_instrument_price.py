"""The price suggested for a purchase date, against the SQL price cache the
gains timeline keeps."""

import sqlite3
from datetime import date, timedelta
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio

import application.use_cases.get_instrument_price as price_module
from application.use_cases.get_instrument_price import GetInstrumentPriceImpl
from application.use_cases.instrument_history_common import InstrumentHistoryLoader
from domain.data_init import DatasourceInitContext
from domain.dezimal import Dezimal
from domain.global_position import EquityType, ProductType
from domain.instrument import InstrumentType
from domain.instrument_history import InstrumentPricePoint, InstrumentSplit
from domain.instrument_price import InstrumentPriceRequest
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.upgrader import DatabaseUpgrader
from infrastructure.repository.db.version_registry import versions
from infrastructure.repository.gains_timeline.gains_timeline_repository import (
    GainsTimelineSQLRepository,
)
from infrastructure.repository.instrument_history.instrument_price_history_repository import (
    InstrumentPriceHistorySQLRepository,
)
from tests.unit.application.use_cases.instrument_history_fakes import (
    FakeHistoryProvider,
)

D = Dezimal
TODAY = date(2025, 6, 2)
ISIN = "US0378331005"
KEY = InstrumentHistoryLoader.price_key(ProductType.STOCK_ETF, ISIN)


def _closes():
    day, points = date(2025, 1, 1), []
    while day < TODAY:
        if day.weekday() < 5:
            points.append(
                InstrumentPricePoint(
                    date=day, price=D(200) + D(day.toordinal() % 50), currency="USD"
                )
            )
        day += timedelta(days=1)
    return points


def _close(day):
    return D(200) + D(day.toordinal() % 50)


class _Rates:
    async def get_historic_rates(self, currencies):
        from domain.exchange_rate import (
            HistoricExchangeRates,
            HistoricExchangeRateSeries,
        )

        days = tuple(date(2025, 1, 1) + timedelta(days=n) for n in range(150))
        return HistoricExchangeRates(
            series={
                "USD": HistoricExchangeRateSeries(
                    days=days, units_per_eur=tuple(D("1.25") for _ in days)
                )
            }
        )


@pytest_asyncio.fixture
async def db(monkeypatch):
    monkeypatch.setattr(price_module, "_today", lambda: TODAY)
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    client = DBClient(connection)
    await DatabaseUpgrader(
        client, versions, DatasourceInitContext(config=AsyncMock())
    ).upgrade()
    yield client
    connection.close()


def _use_case(db, provider):
    return GetInstrumentPriceImpl(
        provider,
        InstrumentPriceHistorySQLRepository(db),
        AsyncMock(),
        _Rates(),
        GainsTimelineSQLRepository(db),
    )


def _ask(day):
    return InstrumentPriceRequest(
        product_type=ProductType.STOCK_ETF,
        day=day,
        currency="EUR",
        isin=ISIN,
        name="Apple",
        equity_type=EquityType.STOCK,
    )


@pytest.mark.asyncio
async def test_suggests_the_last_close_converted_and_keeps_it_for_everyone(db):
    provider = FakeHistoryProvider(_closes())

    # a Sunday takes Friday's close, in euros at Friday's rate
    suggestion = await _use_case(db, provider).execute(_ask(date(2025, 3, 16)))

    assert suggestion.quote_date == date(2025, 3, 14)
    assert suggestion.quote_currency == "USD"
    assert suggestion.price == _close(date(2025, 3, 14)) / D("1.25")
    assert len(provider.calls) == 1

    # another session, with providers down, answers from the cache
    offline = FakeHistoryProvider([])
    later = await _use_case(db, offline).execute(_ask(date(2025, 4, 9)))
    assert later.price == _close(date(2025, 4, 9)) / D("1.25")
    assert later.source == "yfinance"
    assert offline.calls == []

    # and the gains timeline reads the very same rows
    cached = await InstrumentHistoryLoader(
        None, InstrumentPriceHistorySQLRepository(db)
    ).history(
        KEY,
        InstrumentHistoryLoader.request_for(ISIN, InstrumentType.STOCK),
        date(2025, 4, 1),
        date(2025, 4, 30),
        TODAY - timedelta(days=1),
    )
    assert cached[0].date == date(2025, 4, 1)
    assert all(point.source == "yfinance" for point in cached)


@pytest.mark.asyncio
async def test_a_split_since_the_day_is_followed_through_the_split_cache(db):
    split = InstrumentSplit(date=date(2025, 4, 1), ratio=D(4))
    provider = FakeHistoryProvider(_closes(), splits=[split])

    first = await _use_case(db, provider).execute(_ask(date(2025, 3, 12)))
    second = await _use_case(db, FakeHistoryProvider([])).execute(
        _ask(date(2025, 3, 13))
    )

    assert first.price == _close(date(2025, 3, 12)) * 4 / D("1.25")
    assert second.price == _close(date(2025, 3, 13)) * 4 / D("1.25")
    assert len(provider.split_calls) == 1


@pytest.mark.asyncio
async def test_an_unknown_instrument_is_remembered(db):
    provider = FakeHistoryProvider([])

    assert await _use_case(db, provider).execute(_ask(date(2025, 3, 12))) is None
    assert await _use_case(db, provider).execute(_ask(date(2025, 5, 12))) is None

    assert len(provider.calls) == 1
