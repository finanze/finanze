from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from domain.crypto_price_history import CryptoDailyClose, is_settled
from domain.dezimal import Dezimal
from domain.exception.exceptions import InstrumentProviderUnavailable
from infrastructure.client.rates.crypto import (
    coingecko_history_client,
    defillama_client,
)
from infrastructure.client.rates.crypto.coingecko_history_client import (
    CoinGeckoHistoryClient,
)
from infrastructure.client.rates.crypto.crypto_price_history_adapter import (
    CryptoPriceHistoryAdapter,
)
from infrastructure.client.rates.crypto.defillama_client import DefiLlamaClient

D = Dezimal
BITCOIN = {"COINGECKO": "bitcoin"}
DAY = date(2021, 1, 1)


def _stamp(*args):
    return int(datetime(*args, tzinfo=timezone.utc).timestamp())


def _answer(monkeypatch, module, body=None, status=200, error=None):
    response = AsyncMock()
    response.status = status
    response.ok = 200 <= status < 300
    response.json.return_value = body
    get = AsyncMock(return_value=response, side_effect=error)
    monkeypatch.setattr(module, "http_get_with_backoff", get)
    return get


class TestDefiLlama:
    def _body(self, price, stamp, coin="coingecko:bitcoin"):
        return {"coins": {coin: {"symbol": "BTC", "price": price, "timestamp": stamp}}}

    @pytest.mark.asyncio
    async def test_a_day_closes_when_the_next_one_begins(self, monkeypatch):
        get = _answer(
            monkeypatch,
            defillama_client,
            self._body(29234.635279494083, _stamp(2021, 1, 2, 0, 26)),
        )

        close = await DefiLlamaClient().get_close(BITCOIN, DAY)

        assert close == CryptoDailyClose(DAY, D("29234.635279494083"), "defillama")
        assert get.await_args.args[0].endswith(
            f"/prices/historical/{_stamp(2021, 1, 2)}/coingecko:bitcoin"
        )

    @pytest.mark.asyncio
    async def test_old_days_have_one_price_of_the_day(self, monkeypatch):
        day = date(2017, 12, 17)
        get = _answer(
            monkeypatch, defillama_client, self._body(19423, _stamp(2017, 12, 17))
        )

        close = await DefiLlamaClient().get_close(BITCOIN, day)

        assert close.approximate
        assert str(_stamp(2017, 12, 17)) in get.await_args.args[0]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "body",
        [
            {"coins": {}},
            {},
            None,
            {"coins": {"coingecko:bitcoin": {"price": 0, "timestamp": 1}}},
            {"coins": {"coingecko:bitcoin": {"price": 5}}},
            # a price of another moment
            {
                "coins": {
                    "coingecko:bitcoin": {
                        "price": 5,
                        "timestamp": _stamp(2021, 1, 2, 5),
                    }
                }
            },
        ],
    )
    async def test_what_it_does_not_know_is_no_price(self, monkeypatch, body):
        _answer(monkeypatch, defillama_client, body)
        assert await DefiLlamaClient().get_close(BITCOIN, DAY) is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "answer", [dict(status=429), dict(status=500), dict(error=TimeoutError())]
    )
    async def test_a_failure_is_told_apart_from_not_knowing(self, monkeypatch, answer):
        _answer(monkeypatch, defillama_client, **answer)
        with pytest.raises(InstrumentProviderUnavailable):
            await DefiLlamaClient().get_close(BITCOIN, DAY)

    def test_only_covers_coins_it_can_name(self):
        client = DefiLlamaClient()
        assert client.covers(BITCOIN, DAY, date(2026, 1, 1))
        assert not client.covers({"COINMARKETCAP": "1"}, DAY, date(2026, 1, 1))


class TestCoinGecko:
    @pytest.mark.asyncio
    async def test_the_history_of_a_date_is_the_close_before_it(self, monkeypatch):
        get = _answer(
            monkeypatch,
            coingecko_history_client,
            {"market_data": {"current_price": {"usd": 520.41, "eur": 450}}},
        )

        close = await CoinGeckoHistoryClient().get_close(BITCOIN, date(2026, 9, 3))

        assert close == CryptoDailyClose(date(2026, 9, 3), D("520.41"), "coingecko")
        assert get.await_args.kwargs["params"]["date"] == "04-09-2026"

    @pytest.mark.asyncio
    async def test_an_id_cannot_change_the_address_asked(self, monkeypatch):
        get = _answer(monkeypatch, coingecko_history_client, {})
        await CoinGeckoHistoryClient().get_close({"COINGECKO": "../ping?x"}, DAY)
        assert get.await_args.args[0].endswith("/coins/..%2Fping%3Fx/history")

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "answer",
        [
            dict(status=404),
            dict(body={"id": "bitcoin"}),
            dict(body={"market_data": {}}),
        ],
    )
    async def test_what_it_does_not_know_is_no_price(self, monkeypatch, answer):
        _answer(monkeypatch, coingecko_history_client, **answer)
        assert await CoinGeckoHistoryClient().get_close(BITCOIN, DAY) is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "answer", [dict(status=401), dict(status=429), dict(error=OSError())]
    )
    async def test_a_failure_is_told_apart_from_not_knowing(self, monkeypatch, answer):
        _answer(monkeypatch, coingecko_history_client, **answer)
        with pytest.raises(InstrumentProviderUnavailable):
            await CoinGeckoHistoryClient().get_close(BITCOIN, DAY)

    def test_goes_back_a_year(self):
        client, today = CoinGeckoHistoryClient(), date(2026, 12, 15)
        assert client.covers(BITCOIN, today - timedelta(days=363), today)
        assert not client.covers(BITCOIN, today - timedelta(days=364), today)
        assert not client.covers({}, today, today)


class _Client:
    def __init__(self, answer, covers=True):
        self.SOURCE = "fake"
        self._answer = answer
        self._covers = covers

    def covers(self, external_ids, day, today):
        return self._covers

    async def get_close(self, external_ids, day):
        if isinstance(self._answer, Exception):
            raise self._answer
        if self._answer is None:
            return None
        return CryptoDailyClose(day, D(self._answer), f"source {self._answer}")


DOWN = InstrumentProviderUnavailable("down")


class TestAskingEveryProvider:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "answers,price",
        [
            (("100", "104"), "100"),
            (("100", None), "100"),
            ((None, "104"), "104"),
            ((DOWN, "104"), "104"),
            (("100", DOWN), "100"),
            # they do not talk about the same price
            (("100", "106"), None),
            ((None, None), None),
        ],
    )
    async def test_takes_the_first_one_that_the_others_do_not_deny(
        self, answers, price
    ):
        adapter = CryptoPriceHistoryAdapter([_Client(answer) for answer in answers])
        close = await adapter.get_close(BITCOIN, DAY)
        assert (close.price if close else None) == (D(price) if price else None)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("answers", [(DOWN, DOWN), (DOWN, None)])
    async def test_learns_nothing_from_a_failure(self, answers):
        adapter = CryptoPriceHistoryAdapter([_Client(answer) for answer in answers])
        with pytest.raises(InstrumentProviderUnavailable):
            await adapter.get_close(BITCOIN, DAY)

    @pytest.mark.asyncio
    async def test_only_asks_the_ones_that_cover_the_day(self):
        adapter = CryptoPriceHistoryAdapter(
            [_Client(ValueError("asked"), covers=False), _Client("5")]
        )
        assert (await adapter.get_close(BITCOIN, DAY)).price == D(5)


def test_a_day_settles_an_hour_after_it_ends_in_utc():
    assert not is_settled(DAY, datetime(2021, 1, 2, 0, 59, tzinfo=timezone.utc))
    assert is_settled(DAY, datetime(2021, 1, 2, 1, tzinfo=timezone.utc))
