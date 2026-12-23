"""Which provider the dividends of an instrument come from, and how Yahoo's are
read."""

from datetime import date
from unittest.mock import AsyncMock

import pandas as pd
import pytest
from yfinance.exceptions import (
    YFPricesMissingError,
    YFRateLimitError,
    YFTzMissingError,
)

from domain.dezimal import Dezimal
from domain.exception.exceptions import InstrumentProviderUnavailable
from domain.instrument import InstrumentDataRequest, InstrumentType
from domain.instrument_history import (
    InstrumentDividend,
    InstrumentDividends,
    InstrumentSplit,
)
from infrastructure.client.instrument import yfinance_client
from infrastructure.client.instrument.instrument_provider_adapter import (
    InstrumentProviderAdapter,
)
from infrastructure.client.instrument.yfinance_client import YFinanceClient

D = Dezimal
SINCE = date(2025, 1, 1)


def _dividend(day, amount="1", currency="USD", pay_date=None):
    return InstrumentDividend(
        ex_date=date.fromisoformat(day),
        amount=D(amount),
        currency=currency,
        pay_date=pay_date,
    )


def _yahoo(*dividends, symbol="SYM"):
    return InstrumentDividends(list(dividends), "yfinance", symbol)


def _adapter(extraetf=None, yahoo=None, pay_dates=None):
    adapter = InstrumentProviderAdapter(enabled_clients=[])
    adapter._ee, adapter._yf, adapter._tv = AsyncMock(), AsyncMock(), AsyncMock()
    for method, answer in (
        (adapter._ee.get_dividends, extraetf),
        (adapter._yf.get_dividends, yahoo),
        (adapter._tv.get_pay_dates, pay_dates or {}),
    ):
        if isinstance(answer, Exception):
            method.side_effect = answer
        else:
            method.return_value = answer
    return adapter


def _request(instrument_type=InstrumentType.ETF, isin="IE00TEST0001", ticker=None):
    return InstrumentDataRequest(type=instrument_type, isin=isin, ticker=ticker)


class TestProviderChoice:
    @pytest.mark.asyncio
    async def test_etfs_come_from_extraetf(self):
        paid = _dividend("2025-06-18", pay_date=date(2025, 7, 1))
        adapter = _adapter(extraetf=[_dividend("2024-06-18"), paid])

        found = await adapter.get_dividends(_request(), SINCE)

        assert found == InstrumentDividends([paid], "extraetf")
        adapter._yf.get_dividends.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_an_accumulating_etf_is_not_asked_to_yahoo(self):
        adapter = _adapter(extraetf=[])

        assert (await adapter.get_dividends(_request(), SINCE)).dividends == []
        adapter._yf.get_dividends.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("extraetf", [None, RuntimeError("HTTP 503")])
    async def test_yahoo_is_asked_when_extraetf_cannot_say(self, extraetf):
        adapter = _adapter(extraetf, _yahoo(_dividend("2025-06-18")))

        found = await adapter.get_dividends(_request(), SINCE, "VUSA.AS", "yfinance")

        assert (found.source, found.symbol) == ("yfinance", "SYM")
        assert adapter._yf.get_dividends.await_args.args[2] == "VUSA.AS"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "request_",
        [
            _request(InstrumentType.STOCK),
            _request(InstrumentType.MUTUAL_FUND),
            _request(isin=None, ticker="VUSA.AS"),
        ],
    )
    async def test_extraetf_is_only_asked_for_etfs_by_isin(self, request_):
        adapter = _adapter(yahoo=_yahoo())

        await adapter.get_dividends(request_, SINCE, "0P0000", "finect")

        adapter._ee.get_dividends.assert_not_awaited()
        # the symbol of another provider means nothing to Yahoo
        assert adapter._yf.get_dividends.await_args.args[2] is None

    @pytest.mark.asyncio
    async def test_an_instrument_nobody_knows(self):
        assert await _adapter().get_dividends(_request(), SINCE) is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "extraetf, yahoo",
        [
            (RuntimeError("down"), RuntimeError("down")),
            (RuntimeError("down"), None),
            (None, InstrumentProviderUnavailable("down")),
        ],
    )
    async def test_a_failure_is_not_taken_for_no_dividends(self, extraetf, yahoo):
        with pytest.raises(InstrumentProviderUnavailable):
            await _adapter(extraetf, yahoo).get_dividends(_request(), SINCE)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "currency, amount, expected",
        [
            ("GBp", "39.16", ("0.3916", "GBP")),
            ("GBX", "39.16", ("0.3916", "GBP")),
            ("GBP", "0.3916", ("0.3916", "GBP")),
            ("ZAc", "250", ("2.5", "ZAR")),
            ("usd", "0.26", ("0.26", "USD")),
        ],
    )
    async def test_hundredths_become_the_currency(self, currency, amount, expected):
        adapter = _adapter(yahoo=_yahoo(_dividend("2025-06-18", amount, currency)))

        found = await adapter.get_dividends(_request(InstrumentType.STOCK), SINCE)

        assert found.dividends == [_dividend("2025-06-18", *expected)]


class TestPayDates:
    LAST = date(2025, 6, 18)
    PAID = date(2025, 7, 1)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "instrument_type", [InstrumentType.STOCK, InstrumentType.ETF]
    )
    async def test_tradingview_tells_when_the_last_one_was_paid(self, instrument_type):
        found = [_dividend("2025-03-18"), _dividend("2025-06-18")]
        adapter = _adapter(found, _yahoo(*found), {self.LAST: self.PAID})

        dividends = await adapter.get_dividends(_request(instrument_type), SINCE)

        assert [dividend.pay_date for dividend in dividends.dividends] == [
            None,
            self.PAID,
        ]
        adapter._tv.get_pay_dates.assert_awaited_once_with("IE00TEST0001")
        # what the client keeps for the next time stays as it was
        assert found[1].pay_date is None

    @pytest.mark.asyncio
    async def test_the_date_the_fund_gives_is_kept(self):
        known = _dividend("2025-03-18", pay_date=date(2025, 4, 2))
        adapter = _adapter(
            [known, _dividend("2025-06-18")],
            pay_dates={known.ex_date: date(2025, 4, 9), self.LAST: self.PAID},
        )

        found = await adapter.get_dividends(_request(), SINCE)

        assert [dividend.pay_date for dividend in found.dividends] == [
            date(2025, 4, 2),
            self.PAID,
        ]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "request_, dividend",
        [
            (_request(), _dividend("2025-06-18", pay_date=date(2025, 7, 1))),
            (_request(isin=None, ticker="SYM"), _dividend("2025-06-18")),
        ],
    )
    async def test_it_is_not_asked_when_it_cannot_help(self, request_, dividend):
        adapter = _adapter([dividend], _yahoo(dividend))

        await adapter.get_dividends(request_, SINCE)

        adapter._tv.get_pay_dates.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_the_dividends_are_found_without_it(self):
        dividend = _dividend("2025-06-18")
        adapter = _adapter(yahoo=_yahoo(dividend), pay_dates=RuntimeError("HTTP 503"))

        found = await adapter.get_dividends(_request(InstrumentType.STOCK), SINCE)

        assert found.dividends == [dividend]


def _frame(rows):
    index = pd.DatetimeIndex([day for day, _, _ in rows], tz="Europe/Madrid")
    return pd.DataFrame(
        {
            "Close": [1.0] * len(rows),
            "Dividends": [dividend for _, dividend, _ in rows],
            "Stock Splits": [split for _, _, split in rows],
        },
        index=index,
    )


@pytest.fixture
def yahoo(monkeypatch):
    """Yahoo with the listings given: symbol to history frame or error."""

    def build(listings, currencies=None, symbols=None, raw=None, searched=None):
        asked = []

        class _Ticker:
            def __init__(self, symbol):
                self.symbol = symbol
                self.history_metadata = {
                    "currency": (currencies or {}).get(symbol, "EUR")
                }
                self._price_history = type("H", (), {"_dividends": raw})()

            def history(self, **kwargs):
                asked.append((self.symbol, kwargs))
                answer = listings[self.symbol]
                if isinstance(answer, Exception):
                    raise answer
                return answer

        monkeypatch.setattr(yfinance_client.yf, "Ticker", _Ticker)
        client = YFinanceClient()

        async def resolve(query, instrument_type):
            return list((symbols or {}).get(query, listings))

        monkeypatch.setattr(client, "_resolve_symbol_candidates", resolve)
        monkeypatch.setattr(
            client, "_search_symbols", lambda query, _: list(searched or [])
        )
        client.asked = asked
        return client

    return build


STOCK = _request(InstrumentType.STOCK, "ES0113900J37")
MISSING = YFPricesMissingError("SYM", "")


class TestYahoo:
    @pytest.mark.asyncio
    async def test_undoes_the_splits_that_came_later(self, yahoo):
        client = yahoo(
            {
                "ULVR.L": _frame(
                    [
                        ("2025-08-14", 44.055, 0.0),
                        ("2025-12-09", 0.0, 8 / 9),
                        ("2026-02-26", 40.52, 0.0),
                    ]
                )
            },
            currencies={"ULVR.L": "GBp"},
        )

        found = await client.get_dividends(STOCK, SINCE)

        assert (found.source, found.symbol) == ("yfinance", "ULVR.L")
        assert found.dividends == [
            _dividend("2025-08-14", "39.16", "GBp"),
            _dividend("2026-02-26", "40.52", "GBp"),
        ]
        # up to today, or later splits would be missed
        kwargs = client.asked[0][1]
        assert kwargs["start"] == SINCE
        assert kwargs["end"] > date.today()

    @pytest.mark.asyncio
    async def test_the_currency_of_a_dividend_wins_over_the_listing(self, yahoo):
        raw = pd.DataFrame(
            {"Dividends": [0.5], "currency": ["USD"]},
            index=pd.DatetimeIndex(["2025-08-14"], tz="Europe/Madrid"),
        )
        client = yahoo({"SYM": _frame([("2025-08-14", 0.5, 0.0)])}, raw=raw)

        found = await client.get_dividends(STOCK, SINCE)

        assert found.dividends == [_dividend("2025-08-14", "0.5", "USD")]

    @pytest.mark.asyncio
    async def test_looks_for_a_listing_that_has_them(self, yahoo):
        client = yahoo(
            {
                "OLD.F": MISSING,
                "BARE.DE": _frame([("2025-08-14", 0.0, 0.0)]),
                "HOME.MC": _frame([("2025-08-14", 0.1, 0.0)]),
            }
        )

        assert (await client.get_dividends(STOCK, SINCE)).symbol == "HOME.MC"

    @pytest.mark.asyncio
    async def test_one_that_pays_none(self, yahoo):
        client = yahoo({"BRK-B": _frame([("2025-08-14", 0.0, 0.0)])})

        assert await client.get_dividends(STOCK, SINCE) == _yahoo(symbol="BRK-B")

    @pytest.mark.asyncio
    async def test_one_it_does_not_know(self, yahoo):
        assert await yahoo({}).get_dividends(STOCK, SINCE) is None
        assert await yahoo({"OLD.F": MISSING}).get_dividends(STOCK, SINCE) is None

    @pytest.mark.asyncio
    async def test_being_throttled_is_not_paying_none(self, yahoo):
        client = yahoo(
            {
                "HOME.MC": YFRateLimitError(),
                "BARE.DE": _frame([("2025-08-14", 0.0, 0.0)]),
            }
        )

        with pytest.raises(InstrumentProviderUnavailable):
            await client.get_dividends(STOCK, SINCE)

    @pytest.mark.asyncio
    async def test_a_ticker_its_search_does_not_know_either(self, yahoo):
        request = _request(InstrumentType.STOCK, None, "ZZQQXY")
        listings = {"ZZQQXY": YFTzMissingError("ZZQQXY")}

        assert await yahoo(listings).get_dividends(request, SINCE) is None
        with pytest.raises(InstrumentProviderUnavailable):
            await yahoo(listings, searched=["ZZQQXY"]).get_dividends(request, SINCE)

    @pytest.mark.asyncio
    async def test_a_ticker_only_finds_listings_with_that_ticker(self, yahoo):
        paying = _frame([("2025-08-14", 0.1, 0.0)])
        client = yahoo(
            {"SANTANDER.X": paying, "SAN.MC": paying, "SAN": paying},
            symbols={"SAN": ["SANTANDER.X", "SAN.MC", "SAN"], "OTHER": ["SAN.MC"]},
        )

        found = await client.get_dividends(
            _request(InstrumentType.STOCK, None, "SAN"), SINCE
        )
        other = await client.get_dividends(
            _request(InstrumentType.STOCK, None, "OTHER"), SINCE
        )

        assert found.symbol == "SAN"
        assert other is None

    @pytest.mark.asyncio
    async def test_the_listing_prices_come_from_is_the_last_resort(self, yahoo):
        paying = _frame([("2025-08-14", 0.1, 0.0)])
        client = yahoo({"SYM.F": paying, "HOME.MC": paying}, symbols={STOCK.isin: []})
        assert (await client.get_dividends(STOCK, SINCE, "SYM.F")).symbol == "SYM.F"

        client = yahoo(
            {"SYM.F": paying, "HOME.MC": paying}, symbols={STOCK.isin: ["HOME.MC"]}
        )
        assert (await client.get_dividends(STOCK, SINCE, "SYM.F")).symbol == "HOME.MC"


class TestYahooSplits:
    UNTIL = date(2025, 12, 31)

    @pytest.mark.asyncio
    async def test_the_ones_of_its_first_listing(self, yahoo):
        client = yahoo(
            {
                "HOME.MC": _frame([("2025-08-14", 0.0, 10.0), ("2025-08-15", 0.1, 0)]),
                "BARE.DE": _frame([("2025-08-14", 0.0, 0.0)]),
            }
        )

        assert await client.get_splits(STOCK, SINCE, self.UNTIL) == [
            InstrumentSplit(date(2025, 8, 14), D(10))
        ]
        assert await client.get_splits(STOCK, SINCE, self.UNTIL, "BARE.DE") == []

    @pytest.mark.asyncio
    async def test_the_ticker_helps_with_an_isin_it_does_not_know(self, yahoo):
        client = yahoo(
            {"GOOGL": _frame([("2025-08-14", 0.0, 20.0)])},
            symbols={"US02079K3059": [], "GOOGL": ["GOOGLA.X", "GOOGL"]},
        )
        request = _request(InstrumentType.STOCK, "US02079K3059", "GOOGL")

        assert len(await client.get_splits(request, SINCE, self.UNTIL)) == 1
        assert [symbol for symbol, _ in client.asked] == ["GOOGL"]

    @pytest.mark.asyncio
    async def test_not_knowing_it_is_not_having_none(self, yahoo):
        assert await yahoo({}).get_splits(STOCK, SINCE, self.UNTIL) is None

    @pytest.mark.asyncio
    async def test_a_ticker_is_not_of_whatever_its_search_finds_first(self, yahoo):
        client = yahoo(
            {
                "NVIS.DE": _frame([("2025-08-14", 0.0, 0.0)]),
                "NVDA": _frame([("2025-08-14", 0.0, 10.0)]),
            }
        )
        request = _request(InstrumentType.STOCK, None, "NVDA")

        assert len(await client.get_splits(request, SINCE, self.UNTIL)) == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("error", "expected"),
        [(MISSING, []), (YFRateLimitError(), None), (YFTzMissingError("SYM"), None)],
    )
    async def test_failing_is_not_having_none(self, yahoo, error, expected):
        client = yahoo({"SYM": error})

        assert await client.get_splits(STOCK, SINCE, self.UNTIL) == expected
        assert client.asked[0][1]["raise_errors"] is True
