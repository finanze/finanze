import httpx
import pytest
import requests

from infrastructure.client.http.http_session import HttpSession
from infrastructure.client.http.requests_bridge import RequestsBridge

URL = "https://example.com"


def _bridge(answer):
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return answer(request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return RequestsBridge(HttpSession(client)), sent


@pytest.mark.asyncio
async def test_each_request_is_sent_once_and_in_order():
    bridge, sent = _bridge(lambda r: httpx.Response(200, json={"path": r.url.path}))

    def library():
        first = bridge.session.post(f"{URL}/a", json={"n": 1}).json()
        second = bridge.session.get(URL + first["path"] + "/b", params={"q": "ñ"})
        return second.json()["path"]

    assert await bridge.run(library) == "/a/b"
    assert [(r.method, r.url.path) for r in sent] == [("POST", "/a"), ("GET", "/a/b")]
    assert sent[0].content == b'{"n": 1}'
    assert sent[1].url.params["q"] == "ñ"


@pytest.mark.asyncio
async def test_cookies_are_those_of_the_library():
    bridge, sent = _bridge(
        lambda _: httpx.Response(
            200, headers=[("set-cookie", "a=1; Path=/"), ("set-cookie", "b=2; Path=/")]
        )
    )

    await bridge.run(lambda: bridge.session.get(URL))
    assert bridge.session.cookies.get_dict() == {"a": "1", "b": "2"}
    del bridge.session.cookies["a"]
    await bridge.run(lambda: bridge.session.get(URL))

    assert "cookie" not in sent[0].headers
    assert sent[1].headers["cookie"] == "b=2"


@pytest.mark.asyncio
async def test_library_sees_a_network_failure_as_its_own():
    def lost(_):
        raise httpx.ConnectError("lost")

    bridge, sent = _bridge(lost)

    with pytest.raises(requests.ConnectionError, match="lost"):
        await bridge.run(lambda: bridge.session.get(URL))

    assert len(sent) == 1


@pytest.mark.asyncio
async def test_library_handles_the_status_and_the_encoding():
    bridge, _ = _bridge(
        lambda _: httpx.Response(
            404,
            content="año".encode("latin-1"),
            headers={"content-type": "text/plain; charset=latin-1"},
        )
    )

    response = await bridge.run(lambda: bridge.session.get(URL))

    assert (response.status_code, response.ok, response.text) == (404, False, "año")
