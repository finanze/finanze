from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from domain.exception.exceptions import (
    IncompleteFetchData,
    IntegrationSetupError,
    IntegrationSetupErrorCode,
    TooManyRequests,
)
from infrastructure.client.crypto.btb.btb_client import BtbClient

FAKE_ADDRESS = "0xfa4e000000000000000000000000000000000001"
MODULE = "infrastructure.client.crypto.btb.btb_client"

DATA_AGE = {
    "asOf": "2026-12-22T06:34:17.078879179+00:00",
    "ageMinutes": 12,
    "nextFreeRefreshMinutes": 48,
}
LOADING = {
    "wallet": FAKE_ADDRESS,
    "totalUsd": 0,
    "tokens": [],
    "loading": "This wallet is being read in full for the first time.",
}
PAYMENT_REQUIRED = {
    "x402Version": 1,
    "error": "Free limit reached",
    "accepts": [{"scheme": "exact", "network": "base", "maxAmountRequired": "50000"}],
}
UNSUPPORTED_CHAIN = {
    "error": {
        "code": "invalid_arguments",
        "message": "Input validation error: chain must be ethereum, base, bnb, "
        "robinhood, arc, unichain or elysium",
    }
}


def _portfolio(**coverage):
    return {
        "protocols": [],
        "coverage": {
            "chainsFailed": [],
            "chainsNotCovered": [{"chainId": 1135, "chain": "Lisk"}],
            "notReadHereYet": [
                {
                    "protocol": "Curve DEX",
                    "status": "LP positions: see wallet_positions",
                }
            ],
            **coverage,
        },
        "dataAge": DATA_AGE,
    }


def _positions(**overrides):
    return {
        "positions": [],
        "notRead": [],
        "skippedChains": ["Arc"],
        "dataAge": DATA_AGE,
        **overrides,
    }


def _tokens(**overrides):
    return {
        "tokens": [],
        "chainsRead": [
            {"chainId": 1, "chain": "ethereum"},
            {
                "chainId": 56,
                "chain": "bsc",
                "skipped": "never used: no transactions and no gas coin",
            },
        ],
        "tokensOmitted": {"count": 0, "usd": 0.0},
        "dataAge": DATA_AGE,
        **overrides,
    }


def _response(body, status=200, headers=None):
    response = MagicMock()
    response.status = status
    response.ok = status < 400
    response.headers = headers or {}
    response.json = AsyncMock(return_value=body)
    response.text = AsyncMock(return_value=str(body))
    return response


@pytest.fixture
def session():
    session = MagicMock()
    with patch(f"{MODULE}.get_http_session", return_value=session):
        yield session


@pytest.fixture
def sleep():
    with patch(f"{MODULE}.asyncio.sleep", AsyncMock()) as sleep:
        yield sleep


@pytest.fixture
def client(session, sleep):
    return BtbClient()


def _answers(session, *responses):
    session.get = AsyncMock(side_effect=list(responses))


class TestSetup:
    @pytest.mark.asyncio
    async def test_needs_no_credentials(self, client, session):
        _answers(session, _response({}))

        await client.setup({})

        session.get.assert_awaited_once()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "answer", [_response({}, status=503), httpx.ConnectError("down")]
    )
    async def test_unreachable(self, client, session, answer):
        _answers(session, answer)

        with pytest.raises(IntegrationSetupError) as exc_info:
            await client.setup({})

        assert exc_info.value.code == IntegrationSetupErrorCode.UNREACHABLE


class TestCompleteAnswers:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "method,body",
        [
            ("fetch_portfolio", _portfolio()),
            ("fetch_liquidity_positions", _positions()),
            ("fetch_tokens", _tokens()),
        ],
    )
    async def test_documented_limits_and_unused_chains_are_not_failures(
        self, client, session, method, body
    ):
        _answers(session, _response(body))

        assert await getattr(client, method)(FAKE_ADDRESS) == body

    @pytest.mark.asyncio
    async def test_reads_with_the_address_only_and_no_key(self, client, session):
        _answers(session, _response(_portfolio()))

        await client.fetch_portfolio(FAKE_ADDRESS)

        call = session.get.await_args
        assert call.args == ("https://mcp.btb.finance/api/v1/wallet/portfolio",)
        assert call.kwargs["params"] == {"wallet": FAKE_ADDRESS}
        assert set(call.kwargs["headers"]) == {"Accept", "User-Agent"}

    @pytest.mark.asyncio
    async def test_logs_omitted_tokens(self, client, session, caplog):
        _answers(
            session, _response(_tokens(tokensOmitted={"count": 160, "usd": 116.62}))
        )

        await client.fetch_tokens(FAKE_ADDRESS)

        assert "160 more worth 116.62 USD" in caplog.text


class TestIncompleteAnswers:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "method,body,affected",
        [
            (
                "fetch_portfolio",
                _portfolio(
                    chainsFailed=[
                        {
                            "chainId": 8453,
                            "chain": "Base",
                            "notRead": ["Aave V3"],
                        },
                        {"chainId": 137, "chain": "Polygon"},
                    ]
                ),
                ["Base", "Polygon"],
            ),
            (
                "fetch_liquidity_positions",
                _positions(notRead=["Base Uniswap V4"]),
                ["Base Uniswap V4"],
            ),
            (
                "fetch_tokens",
                _tokens(
                    chainsRead=[
                        {"chainId": 1, "chain": "ethereum"},
                        {
                            "chainId": 10,
                            "chain": "optimism",
                            "partial": "chain timed out",
                        },
                    ]
                ),
                ["optimism"],
            ),
        ],
    )
    async def test_names_what_was_not_read(
        self, client, session, method, body, affected
    ):
        _answers(session, _response(body))

        with pytest.raises(IncompleteFetchData) as exc_info:
            await getattr(client, method)(FAKE_ADDRESS)

        assert exc_info.value.affected == affected

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "method,body",
        [
            ("fetch_portfolio", {"protocols": []}),
            ("fetch_portfolio", {"coverage": {"chainsFailed": []}}),
            ("fetch_liquidity_positions", {"positions": []}),
            ("fetch_tokens", {"tokens": []}),
            ("fetch_tokens", ["unexpected"]),
        ],
    )
    async def test_missing_sections_are_incomplete(self, client, session, method, body):
        _answers(session, _response(body))

        with pytest.raises(IncompleteFetchData):
            await getattr(client, method)(FAKE_ADDRESS)

    @pytest.mark.asyncio
    async def test_waits_for_the_first_read(self, client, session, sleep):
        _answers(
            session, _response(LOADING), _response(LOADING), _response(_portfolio())
        )

        await client.fetch_portfolio(FAKE_ADDRESS)

        assert sleep.await_count == 2

    @pytest.mark.asyncio
    async def test_gives_up_on_a_wallet_that_keeps_loading(self, client, session):
        session.get = AsyncMock(return_value=_response(LOADING))

        with pytest.raises(IncompleteFetchData):
            await client.fetch_portfolio(FAKE_ADDRESS)

        assert session.get.await_count == BtbClient.MAX_LOADING_RETRIES + 1

    @pytest.mark.asyncio
    async def test_old_data_is_incomplete(self, client, session):
        body = {**_portfolio(), "dataAge": {**DATA_AGE, "ageMinutes": 600}}
        _answers(session, _response(body))

        with pytest.raises(IncompleteFetchData):
            await client.fetch_portfolio(FAKE_ADDRESS)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "answer",
        [
            _response(UNSUPPORTED_CHAIN, status=400),
            _response({}, status=500),
            httpx.ReadTimeout("timed out"),
        ],
    )
    async def test_failed_requests_are_never_an_empty_wallet(
        self, client, session, answer
    ):
        _answers(session, answer)

        with pytest.raises(IncompleteFetchData):
            await client.fetch_liquidity_positions(FAKE_ADDRESS)

    @pytest.mark.asyncio
    async def test_a_dropped_connection_is_tried_once_more(self, client, session):
        dropped = httpx.RemoteProtocolError("Server disconnected")
        _answers(session, dropped, _response(_positions()))

        assert await client.fetch_liquidity_positions(FAKE_ADDRESS) == _positions()

        down = httpx.ConnectError("down")
        _answers(session, down, down)
        with pytest.raises(IncompleteFetchData):
            await client.fetch_liquidity_positions(FAKE_ADDRESS)
        assert session.get.await_count == 2


class TestRateLimit:
    @pytest.mark.asyncio
    async def test_402_waits_for_retry_after_and_never_pays(
        self, client, session, sleep
    ):
        limited = _response(PAYMENT_REQUIRED, status=402, headers={"retry-after": "17"})
        _answers(session, limited, _response(_portfolio()))

        await client.fetch_portfolio(FAKE_ADDRESS)

        sleep.assert_awaited_once_with(17.0)
        limited.json.assert_not_awaited()
        first, second = session.get.await_args_list
        assert first == second

    @pytest.mark.asyncio
    async def test_persistent_402_stops_further_requests(self, client, session):
        session.get = AsyncMock(
            return_value=_response(
                PAYMENT_REQUIRED, status=402, headers={"Retry-After": "30"}
            )
        )

        with pytest.raises(TooManyRequests):
            await client.fetch_portfolio(FAKE_ADDRESS)
        sent = session.get.await_count
        assert sent == BtbClient.MAX_RATE_LIMIT_RETRIES + 1

        with pytest.raises(TooManyRequests):
            await client.fetch_tokens(FAKE_ADDRESS)
        assert session.get.await_count == sent

    @pytest.mark.asyncio
    async def test_long_retry_after_fails_at_once(self, client, session, sleep):
        _answers(
            session,
            _response(PAYMENT_REQUIRED, status=402, headers={"retry-after": "3600"}),
        )

        with pytest.raises(TooManyRequests):
            await client.fetch_portfolio(FAKE_ADDRESS)

        sleep.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_402_without_retry_after_still_backs_off(
        self, client, session, sleep
    ):
        _answers(
            session, _response(PAYMENT_REQUIRED, status=402), _response(_portfolio())
        )

        await client.fetch_portfolio(FAKE_ADDRESS)

        sleep.assert_awaited_once_with(BtbClient.DEFAULT_RETRY_AFTER_SECONDS)
