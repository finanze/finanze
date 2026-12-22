from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio

from infrastructure.client.instrument.tradingview_client import TradingViewClient

ISIN = "US1912161007"
# 2026-11-30, 2026-12-01, 2026-12-15, 2027-03-12 and 2027-04-01, before noon UTC
NOV_30, DEC_1, DEC_15 = 1796039940, 1796126340, 1797335940
MAR_12, APR_1 = 1804852740, 1806580740


def _client(status=200, body=None) -> TradingViewClient:
    response = MagicMock(ok=200 <= status < 300, status=status)
    response.json = AsyncMock(return_value=body)
    response.text = AsyncMock(return_value="error")
    response.raise_for_status = MagicMock(side_effect=RuntimeError(f"HTTP {status}"))
    client = TradingViewClient()
    client._session = MagicMock()
    client._session.post = AsyncMock(return_value=response)
    return client


def _rows(*rows):
    return {"data": [{"s": "NYSE:KO", "d": list(row)} for row in rows]}


@pytest_asyncio.fixture(autouse=True)
async def _clear_cache():
    await TradingViewClient.get_pay_dates.cache.clear()
    yield
    await TradingViewClient.get_pay_dates.cache.clear()


class TestPayDates:
    @pytest.mark.asyncio
    async def test_of_the_last_dividend_and_the_next_in_every_listing(self):
        client = _client(
            body=_rows(
                (DEC_1, DEC_15, MAR_12, APR_1),
                (NOV_30, DEC_15, None, None),
            )
        )

        assert await client.get_pay_dates(ISIN) == {
            date(2026, 11, 30): date(2026, 12, 15),
            date(2026, 12, 1): date(2026, 12, 15),
            date(2027, 3, 12): date(2027, 4, 1),
        }
        body = client._session.post.await_args.kwargs["json"]
        assert body["filter"] == [{"left": "isin", "operation": "equal", "right": ISIN}]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "body",
        [
            {"totalCount": 0, "data": []},
            _rows((None, None, None, None)),
            _rows((DEC_1, None, None, None)),
            # paid before it could be known who was owed
            _rows((DEC_15, DEC_1, None, None)),
        ],
    )
    async def test_unknown(self, body):
        assert await _client(body=body).get_pay_dates(ISIN) == {}

    @pytest.mark.asyncio
    async def test_a_failure_is_not_kept_as_an_answer(self):
        with pytest.raises(RuntimeError, match="HTTP 503"):
            await _client(status=503).get_pay_dates(ISIN)

        client = _client(body=_rows((DEC_1, DEC_15, None, None)))
        assert len(await client.get_pay_dates(ISIN)) == 1
