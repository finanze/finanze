from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

from domain.instrument import InstrumentDataRequest, InstrumentType
from infrastructure.client.instrument.ft_client import FtClient


@pytest.mark.asyncio
async def test_search_uses_impersonated_session_request():
    response = MagicMock(ok=True)
    response.json = AsyncMock(
        return_value={
            "equities": [
                {"name": "Apple Inc.", "symbol": "AAPL:XNAS"},
            ]
        }
    )

    with patch(
        "infrastructure.client.instrument.ft_client.new_impersonated_http_session"
    ) as new_session:
        session = MagicMock()
        session.headers = {}
        session.request = AsyncMock(return_value=response)
        new_session.return_value = session

        client = FtClient()
        results = await client.search(
            InstrumentDataRequest(type=InstrumentType.STOCK, ticker="AAPL")
        )

    assert len(results) == 1
    assert results[0].name == "Apple Inc."
    assert results[0].symbol == "AAPL"
    assert results[0].market == "XNAS"
    assert results[0].type == InstrumentType.STOCK
    new_session.assert_called_once_with(impersonate="chrome146")
    assert "Chrome/146" in session.headers["User-Agent"]
    session.request.assert_awaited_once_with(
        "GET",
        client.BASE_URL,
        params={"partial": "AAPL", "only": "equities", "count": "100"},
        timeout=10,
    )


FUND_EQUITY = {"name": "Vanguard Global Stock Index Fund", "symbol": "IE00B03HD191:EUR"}


def _response(status: int, body: dict | None = None):
    response = MagicMock(ok=200 <= status < 300, status=status)
    response.json = AsyncMock(return_value=body)
    response.text = AsyncMock(return_value="<title>Security check</title>")
    response.raise_for_status = MagicMock(side_effect=RuntimeError(f"HTTP {status}"))
    return response


def _sessions_by_profile(responses: dict[str, object]):
    """One mocked session per impersonation profile, answering what is given."""
    sessions = {}

    def factory(impersonate):
        session = MagicMock()
        session.headers = {}
        session.request = AsyncMock(return_value=responses[impersonate])
        sessions[impersonate] = session
        return session

    return factory, sessions


@pytest_asyncio.fixture(autouse=True)
async def _clear_search_cache():
    await FtClient._search_equities.cache.clear()
    yield
    await FtClient._search_equities.cache.clear()


def _fund_request():
    return InstrumentDataRequest(type=InstrumentType.MUTUAL_FUND, isin="IE00B03HD191")


@pytest.mark.asyncio
async def test_rejected_profile_is_retried_with_the_next_one():
    factory, sessions = _sessions_by_profile(
        {
            "chrome146": _response(403),
            "safari184_ios": _response(200, {"equities": [FUND_EQUITY]}),
        }
    )
    with patch(
        "infrastructure.client.instrument.ft_client.new_impersonated_http_session",
        side_effect=factory,
    ):
        results = await FtClient().search(_fund_request())

    assert [r.isin for r in results] == ["IE00B03HD191"]
    assert results[0].currency == "EUR"
    assert "Safari" in sessions["safari184_ios"].headers["User-Agent"]
    sessions["chrome146"].request.assert_awaited_once()
    sessions["safari184_ios"].request.assert_awaited_once()


@pytest.mark.asyncio
async def test_working_profile_is_not_retried():
    factory, sessions = _sessions_by_profile(
        {"chrome146": _response(200, {"equities": [FUND_EQUITY]})}
    )
    with patch(
        "infrastructure.client.instrument.ft_client.new_impersonated_http_session",
        side_effect=factory,
    ):
        results = await FtClient().search(_fund_request())

    assert len(results) == 1
    assert list(sessions) == ["chrome146"]


@pytest.mark.asyncio
async def test_every_profile_rejected_raises():
    factory, sessions = _sessions_by_profile(
        {"chrome146": _response(403), "safari184_ios": _response(403)}
    )
    with patch(
        "infrastructure.client.instrument.ft_client.new_impersonated_http_session",
        side_effect=factory,
    ):
        with pytest.raises(RuntimeError, match="HTTP 403"):
            await FtClient().search(_fund_request())

    assert set(sessions) == {"chrome146", "safari184_ios"}


@pytest.mark.asyncio
async def test_other_errors_are_not_retried():
    factory, sessions = _sessions_by_profile({"chrome146": _response(503)})
    with patch(
        "infrastructure.client.instrument.ft_client.new_impersonated_http_session",
        side_effect=factory,
    ):
        with pytest.raises(RuntimeError, match="HTTP 503"):
            await FtClient().search(_fund_request())

    assert list(sessions) == ["chrome146"]
