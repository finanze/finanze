from datetime import date, timedelta
from unittest.mock import AsyncMock

import pytest

import application.use_cases.get_instrument_price as price_module
from application.use_cases.get_instrument_price import GetInstrumentPriceImpl
from application.use_cases.instrument_history_common import InstrumentHistoryLoader
from domain.crypto_price_history import CryptoDailyClose
from domain.dezimal import Dezimal
from domain.exception.exceptions import InstrumentProviderUnavailable
from domain.exchange_rate import HistoricExchangeRates, HistoricExchangeRateSeries
from domain.gains_timeline import GainsSplit
from domain.global_position import EquityType, ProductType
from domain.instrument import InstrumentInfo, InstrumentType
from domain.instrument_history import InstrumentPricePoint, InstrumentSplit
from domain.instrument_price import InstrumentPriceRequest
from tests.unit.application.use_cases.instrument_history_fakes import (
    FakeHistoryProvider,
    MemoryPriceHistory,
)

D = Dezimal
TODAY = date(2025, 6, 2)  # a Monday
ISIN = "IE00B4L5Y983"
FUND_ISIN = "LU0996182563"


def _closes(currency="EUR", start=date(2025, 1, 1), end=date(2025, 5, 30)):
    """Weekday closes worth 100 plus the day of the year."""
    points = []
    day = start
    while day <= end:
        if day.weekday() < 5:
            points.append(
                InstrumentPricePoint(
                    date=day,
                    price=D(100 + day.timetuple().tm_yday),
                    currency=currency,
                )
            )
        day += timedelta(days=1)
    return points


def _close(day):
    return D(100 + day.timetuple().tm_yday)


def _rates(**series):
    return HistoricExchangeRates(
        series={
            currency: HistoricExchangeRateSeries(
                days=tuple(day for day, _ in values),
                units_per_eur=tuple(D(rate) for _, rate in values),
            )
            for currency, values in series.items()
        }
    )


@pytest.fixture(autouse=True)
def frozen_today(monkeypatch):
    monkeypatch.setattr(price_module, "_today", lambda: TODAY)


def _use_case(
    provider=None,
    storage=None,
    info=None,
    rates=None,
    splits=(),
):
    fx = AsyncMock()
    fx.get_historic_rates.return_value = rates
    info_provider = AsyncMock()
    info_provider.get_info.return_value = info
    gains = AsyncMock()
    gains.get_split_ratios.return_value = list(splits)
    return GetInstrumentPriceImpl(
        provider,
        storage if storage is not None else MemoryPriceHistory(),
        info_provider,
        fx,
        gains,
    ), info_provider


def _ask(day, currency="EUR", product_type=ProductType.STOCK_ETF, **overrides):
    fields = dict(
        product_type=product_type,
        day=day,
        currency=currency,
        isin=ISIN if product_type == ProductType.STOCK_ETF else FUND_ISIN,
        name="World",
        equity_type=EquityType.ETF if product_type == ProductType.STOCK_ETF else None,
    )
    fields.update(overrides)
    return InstrumentPriceRequest(**fields)


class TestTheDay:
    @pytest.mark.asyncio
    async def test_a_trading_day_takes_its_own_close(self):
        use_case, _ = _use_case(FakeHistoryProvider(_closes()))

        suggestion = await use_case.execute(_ask(date(2025, 3, 12)))

        assert suggestion.quote_date == date(2025, 3, 12)
        assert suggestion.price == _close(date(2025, 3, 12))
        assert suggestion.currency == "EUR"
        assert suggestion.source == "yfinance"

    @pytest.mark.asyncio
    async def test_a_weekend_takes_the_last_close_before_it(self):
        use_case, _ = _use_case(FakeHistoryProvider(_closes()))

        suggestion = await use_case.execute(_ask(date(2025, 3, 16)))

        assert suggestion.day == date(2025, 3, 16)
        assert suggestion.quote_date == date(2025, 3, 14)
        assert suggestion.price == _close(date(2025, 3, 14))

    @pytest.mark.asyncio
    async def test_a_close_too_old_says_nothing(self):
        # nothing traded for two weeks before the day
        points = [
            point
            for point in _closes()
            if not date(2025, 3, 1) <= point.date <= date(2025, 3, 14)
        ]
        use_case, _ = _use_case(FakeHistoryProvider(points))

        assert await use_case.execute(_ask(date(2025, 3, 12))) is None

    @pytest.mark.asyncio
    async def test_today_and_later_are_left_to_the_current_price(self):
        provider = FakeHistoryProvider(_closes())
        use_case, _ = _use_case(provider)

        assert await use_case.execute(_ask(TODAY)) is None
        assert await use_case.execute(_ask(TODAY + timedelta(days=3))) is None
        assert provider.calls == []


class TestTheCache:
    @pytest.mark.asyncio
    async def test_one_fetch_serves_every_later_day(self):
        storage = MemoryPriceHistory()
        provider = FakeHistoryProvider(_closes())
        use_case, _ = _use_case(provider, storage)

        await use_case.execute(_ask(date(2025, 3, 12)))
        await use_case.execute(_ask(date(2025, 4, 2)))
        await use_case.execute(_ask(date(2025, 5, 20)))

        assert len(provider.calls) == 1
        assert provider.calls[0][1:] == (date(2025, 3, 7), TODAY)
        assert "STOCK_ETF:" + ISIN in storage.points

    @pytest.mark.asyncio
    async def test_reads_what_the_gains_timeline_cached(self):
        storage = MemoryPriceHistory()
        await storage.upsert(
            InstrumentHistoryLoader.price_key(ProductType.STOCK_ETF, ISIN),
            _closes(end=date(2025, 6, 1)),
            "justetf",
        )
        provider = FakeHistoryProvider([])
        use_case, _ = _use_case(provider, storage)

        suggestion = await use_case.execute(_ask(date(2025, 3, 12)))

        assert suggestion.price == _close(date(2025, 3, 12))
        assert suggestion.source == "justetf"
        assert provider.calls == []

    @pytest.mark.asyncio
    async def test_an_unknown_instrument_says_nothing_and_is_not_asked_again(self):
        storage = MemoryPriceHistory()
        provider = FakeHistoryProvider([])
        use_case, _ = _use_case(provider, storage)

        assert await use_case.execute(_ask(date(2025, 3, 12))) is None
        assert await use_case.execute(_ask(date(2025, 4, 12))) is None

        assert len(provider.calls) == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "overrides",
        [
            {"isin": None, "ticker": None},
            {"isin": " ", "ticker": ""},
        ],
    )
    async def test_never_looks_an_instrument_up_by_its_name(self, overrides):
        provider = FakeHistoryProvider(_closes())
        use_case, _ = _use_case(provider)

        assert await use_case.execute(_ask(date(2025, 3, 12), **overrides)) is None
        assert provider.calls == []

    @pytest.mark.asyncio
    async def test_a_stock_can_go_by_its_ticker(self):
        provider = FakeHistoryProvider(_closes())
        use_case, _ = _use_case(provider)

        suggestion = await use_case.execute(
            _ask(date(2025, 3, 12), isin=None, ticker="MSFT", equity_type=None)
        )

        assert suggestion.price == _close(date(2025, 3, 12))
        request = provider.calls[0][0]
        assert request.ticker == "MSFT"
        assert request.type == InstrumentType.STOCK


class TestCurrency:
    @pytest.mark.asyncio
    async def test_converts_at_the_rate_of_the_close(self):
        rates = _rates(
            USD=[(date(2025, 3, 11), "1.10"), (date(2025, 3, 12), "1.25")],
        )
        use_case, _ = _use_case(FakeHistoryProvider(_closes("USD")), rates=rates)

        suggestion = await use_case.execute(_ask(date(2025, 3, 12)))

        assert suggestion.quote_currency == "USD"
        assert suggestion.quote_price == _close(date(2025, 3, 12))
        assert suggestion.price == _close(date(2025, 3, 12)) / D("1.25")
        assert suggestion.currency == "EUR"

    @pytest.mark.asyncio
    async def test_without_that_day_s_rate_says_nothing(self):
        use_case, _ = _use_case(FakeHistoryProvider(_closes("USD")), rates=None)

        assert await use_case.execute(_ask(date(2025, 3, 12))) is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("quoted_in, units", [("GBp", 100), ("GBP", 1)])
    async def test_only_pence_are_turned_into_pounds(self, quoted_in, units):
        use_case, _ = _use_case(FakeHistoryProvider(_closes(quoted_in)))

        suggestion = await use_case.execute(_ask(date(2025, 3, 12), currency="GBP"))

        assert suggestion.quote_currency == "GBP"
        assert suggestion.price == _close(date(2025, 3, 12)) / D(units)

    @pytest.mark.asyncio
    async def test_finect_closes_count_once_the_fund_confirms_its_currency(self):
        info = InstrumentInfo(
            name="Fund", currency="EUR", type=InstrumentType.MUTUAL_FUND, price=D(1)
        )
        provider = FakeHistoryProvider(_closes(), source="finect")
        use_case, info_provider = _use_case(provider, info=info)

        suggestion = await use_case.execute(
            _ask(date(2025, 3, 12), product_type=ProductType.FUND)
        )

        assert suggestion.price == _close(date(2025, 3, 12))
        assert suggestion.source == "finect"
        assert info_provider.get_info.await_args.args[0].isin == FUND_ISIN
        assert provider.calls[0][0].type == InstrumentType.MUTUAL_FUND

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "info",
        [
            None,
            InstrumentInfo(
                name="Fund",
                currency="USD",
                type=InstrumentType.MUTUAL_FUND,
                price=D(1),
            ),
        ],
    )
    async def test_finect_closes_in_a_currency_nobody_confirms_say_nothing(self, info):
        # Finect labels the series with the currency it was asked for
        provider = FakeHistoryProvider(_closes(), source="finect")
        use_case, _ = _use_case(provider, info=info)

        assert (
            await use_case.execute(
                _ask(date(2025, 3, 12), product_type=ProductType.FUND)
            )
            is None
        )

    @pytest.mark.asyncio
    async def test_closes_of_unknown_origin_say_nothing(self):
        storage = MemoryPriceHistory()
        await storage.upsert(
            InstrumentHistoryLoader.price_key(ProductType.STOCK_ETF, ISIN),
            _closes(end=date(2025, 6, 1)),
            "unknown",
        )
        use_case, _ = _use_case(FakeHistoryProvider([]), storage)

        assert await use_case.execute(_ask(date(2025, 3, 12))) is None


class TestSplits:
    @pytest.mark.asyncio
    async def test_a_later_split_gives_the_price_of_a_share_as_held_that_day(self):
        split = InstrumentSplit(date=date(2025, 4, 1), ratio=D(4))
        provider = FakeHistoryProvider(_closes(), splits=[split])
        use_case, _ = _use_case(provider)

        before = await use_case.execute(_ask(date(2025, 3, 12)))
        after = await use_case.execute(_ask(date(2025, 4, 2)))

        assert before.price == _close(date(2025, 3, 12)) * 4
        assert before.quote_price == _close(date(2025, 3, 12))
        assert after.price == _close(date(2025, 4, 2))

    @pytest.mark.asyncio
    async def test_splits_entered_by_hand_count_too(self):
        manual = GainsSplit(
            product_type=ProductType.STOCK_ETF,
            asset_key=ISIN,
            day=date(2025, 4, 1),
            ratio=D(2),
        )
        use_case, _ = _use_case(FakeHistoryProvider(_closes()), splits=[manual])

        suggestion = await use_case.execute(_ask(date(2025, 3, 12)))

        assert suggestion.price == _close(date(2025, 3, 12)) * 2

    @pytest.mark.asyncio
    async def test_a_split_after_a_close_that_may_not_follow_it_says_nothing(self):
        split = InstrumentSplit(date=date(2025, 4, 1), ratio=D(4))
        provider = FakeHistoryProvider(_closes(), source="justetf", splits=[split])
        use_case, _ = _use_case(provider)

        assert await use_case.execute(_ask(date(2025, 3, 12))) is None
        assert (await use_case.execute(_ask(date(2025, 4, 2)))).price == _close(
            date(2025, 4, 2)
        )


class TestCoins:
    DAY = date(2025, 3, 12)

    def _coins(self, close=None, rates=None, storage=None):
        use_case, _ = _use_case(storage=storage, rates=rates)
        history = AsyncMock()
        if isinstance(close, Exception):
            history.get_close.side_effect = close
        else:
            history.get_close.return_value = close
        use_case._crypto = history
        return use_case, history

    def _ask(self, currency="USD", **overrides):
        return InstrumentPriceRequest(
            **{
                "product_type": ProductType.CRYPTO,
                "day": self.DAY,
                "currency": currency,
                "external_ids": {"COINGECKO": "shiba-inu"},
                **overrides,
            }
        )

    @pytest.mark.asyncio
    async def test_converts_the_close_at_the_rate_of_its_day(self):
        use_case, _ = self._coins(
            CryptoDailyClose(self.DAY, D("0.00001"), "coingecko"),
            _rates(USD=[(self.DAY, "1.25")]),
        )

        suggestion = await use_case.execute(self._ask("EUR"))

        assert suggestion.price == D("0.000008")
        assert (suggestion.quote_price, suggestion.quote_currency) == (
            D("0.00001"),
            "USD",
        )

    @pytest.mark.asyncio
    async def test_without_a_rate_says_nothing(self):
        use_case, _ = self._coins(CryptoDailyClose(self.DAY, D(1), "coingecko"))
        assert await use_case.execute(self._ask("EUR")) is None

    @pytest.mark.asyncio
    async def test_a_known_close_is_asked_once(self):
        storage = MemoryPriceHistory()
        use_case, history = self._coins(
            CryptoDailyClose(self.DAY, D(1), "defillama", approximate=True),
            storage=storage,
        )

        first = await use_case.execute(self._ask())
        second = await use_case.execute(self._ask())

        assert first == second
        assert second.approximate and second.source == "defillama"
        assert history.get_close.await_count == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize("close", [None, InstrumentProviderUnavailable("down")])
    async def test_an_unknown_close_is_asked_again(self, close):
        use_case, history = self._coins(close)

        assert await use_case.execute(self._ask()) is None
        assert await use_case.execute(self._ask()) is None
        assert history.get_close.await_count == 2

    @pytest.mark.asyncio
    async def test_never_looks_a_coin_up_by_its_symbol(self):
        use_case, history = self._coins(CryptoDailyClose(self.DAY, D(1), "coingecko"))
        assert (
            await use_case.execute(
                self._ask(external_ids={}, ticker="BTC", name="Bitcoin")
            )
            is None
        )
        history.get_close.assert_not_awaited()
