import logging
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from domain.crypto import (
    CryptoCurrencyType,
    CryptoFetchedPosition,
    CryptoFetchRequest,
    CryptoFetchResult,
    CryptoFetchResults,
)
from domain.dezimal import Dezimal
from domain.exception.exceptions import TooManyRequests
from infrastructure.client.entity.crypto.provider_fallback import fetch_with_fallback

A1 = "addr-1"
A2 = "addr-2"
A3 = "addr-3"
LOG = logging.getLogger(__name__)


def _result(address: str, balance: str) -> CryptoFetchResult:
    return CryptoFetchResult(
        address=address,
        has_txs=True,
        assets=[
            CryptoFetchedPosition(
                id=uuid4(),
                symbol="BTC",
                balance=Dezimal(balance),
                type=CryptoCurrencyType.NATIVE,
            )
        ],
    )


def _results(**balances) -> CryptoFetchResults:
    return CryptoFetchResults(
        results={
            address: _result(address, balance) for address, balance in balances.items()
        }
    )


def _client(**kwargs):
    client = MagicMock()
    client.fetch = AsyncMock(**kwargs)
    return client


def _request(*addresses, txs=False, include_wallet_tokens=False):
    return CryptoFetchRequest(
        integrations={},
        addresses=list(addresses),
        txs=txs,
        include_wallet_tokens=include_wallet_tokens,
    )


def _balances(results: CryptoFetchResults) -> dict[str, Dezimal]:
    return {a: r.assets[0].balance for a, r in results.results.items() if r}


class TestFetchWithFallback:
    @pytest.mark.asyncio
    async def test_primary_answer_is_used(self):
        primary = _client(return_value=_results(**{A1: "1"}))
        fallback = _client()

        results = await fetch_with_fallback(
            primary, fallback, _request(A1), LOG, "Bitcoin"
        )

        assert _balances(results) == {A1: Dezimal(1)}
        fallback.fetch.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_primary_error_asks_fallback_for_everything(self):
        primary = _client(side_effect=RuntimeError("HTTP 503"))
        fallback = _client(return_value=_results(**{A1: "1", A2: "2"}))

        results = await fetch_with_fallback(
            primary, fallback, _request(A1, A2, txs=True), LOG, "Bitcoin"
        )

        assert _balances(results) == {A1: Dezimal(1), A2: Dezimal(2)}
        fallback_request = fallback.fetch.await_args.args[0]
        assert fallback_request.addresses == [A1, A2]
        assert fallback_request.txs is True

    @pytest.mark.asyncio
    async def test_rate_limit_keeps_completed_and_asks_the_rest(self):
        primary = _client(side_effect=TooManyRequests(_results(**{A1: "1"})))
        fallback = _client(return_value=_results(**{A2: "2", A3: "3"}))

        results = await fetch_with_fallback(
            primary,
            fallback,
            _request(A1, A2, A3, include_wallet_tokens=True),
            LOG,
            "Bitcoin",
        )

        assert _balances(results) == {
            A1: Dezimal(1),
            A2: Dezimal(2),
            A3: Dezimal(3),
        }
        fallback_request = fallback.fetch.await_args.args[0]
        assert fallback_request.addresses == [A2, A3]
        assert fallback_request.include_wallet_tokens is True

    @pytest.mark.asyncio
    async def test_unknown_address_answered_by_primary_is_not_asked_again(self):
        completed = CryptoFetchResults(results={A1: None})
        primary = _client(side_effect=TooManyRequests(completed))
        fallback = _client(return_value=_results(**{A2: "2"}))

        results = await fetch_with_fallback(
            primary, fallback, _request(A1, A2), LOG, "Bitcoin"
        )

        assert results.results[A1] is None
        assert fallback.fetch.await_args.args[0].addresses == [A2]

    @pytest.mark.asyncio
    async def test_rate_limit_after_everything_was_answered(self):
        primary = _client(side_effect=TooManyRequests(_results(**{A1: "1"})))
        fallback = _client()

        results = await fetch_with_fallback(
            primary, fallback, _request(A1), LOG, "Bitcoin"
        )

        assert _balances(results) == {A1: Dezimal(1)}
        fallback.fetch.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_rate_limit_without_completed_results(self):
        primary = _client(side_effect=TooManyRequests())
        fallback = _client(return_value=_results(**{A1: "1"}))

        results = await fetch_with_fallback(
            primary, fallback, _request(A1), LOG, "Bitcoin"
        )

        assert _balances(results) == {A1: Dezimal(1)}

    @pytest.mark.asyncio
    async def test_fallback_error_propagates_when_both_fail(self):
        primary = _client(side_effect=RuntimeError("primary down"))
        fallback = _client(side_effect=TooManyRequests())

        with pytest.raises(TooManyRequests):
            await fetch_with_fallback(primary, fallback, _request(A1), LOG, "Bitcoin")
