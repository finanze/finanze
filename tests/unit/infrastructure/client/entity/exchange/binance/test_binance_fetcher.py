from unittest.mock import AsyncMock, MagicMock

import pytest

from domain.fetch_result import FetchOptions
from infrastructure.client.entity.exchange.binance.binance_fetcher import (
    BinanceFetcher,
)


def _fetcher(**failing):
    fetcher = BinanceFetcher()
    answers = {
        "get_exchange_info": {
            "symbols": [
                {
                    "symbol": "BTCEUR",
                    "status": "TRADING",
                    "baseAsset": "BTC",
                    "quoteAsset": "EUR",
                },
            ]
        },
        "get_spot_account": {
            "balances": [
                {"asset": "BTC", "free": "1", "locked": "0"},
                {"asset": "EUR", "free": "1", "locked": "0"},
            ]
        },
        "get_deposit_history": [],
        "get_withdrawal_history": [],
        "get_my_trades": [],
    }
    fetcher._client = MagicMock()
    for name, answer in answers.items():
        setattr(
            fetcher._client,
            name,
            AsyncMock(return_value=answer, side_effect=failing.get(name)),
        )
    return fetcher


@pytest.mark.asyncio
async def test_a_full_read_is_complete():
    fetcher = _fetcher()

    assert not (await fetcher.transactions(set(), FetchOptions())).incomplete
    fetcher._client.get_my_trades.assert_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failing", ["get_my_trades", "get_deposit_history", "get_withdrawal_history"]
)
async def test_tells_when_some_trades_may_be_missing(failing):
    fetcher = _fetcher(**{failing: RuntimeError("boom")})

    assert (await fetcher.transactions(set(), FetchOptions())).incomplete
