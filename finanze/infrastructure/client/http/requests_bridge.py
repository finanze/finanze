from collections.abc import Callable
from typing import TypeVar

import httpx
import requests
from requests.adapters import BaseAdapter
from requests.utils import get_encoding_from_headers

from infrastructure.client.http.http_session import HttpSession

T = TypeVar("T")

# Left to our session, which knows what it can decompress
_OWN_HEADERS = ("accept-encoding", "content-length")


class _AnswerNeeded(BaseException):
    """Not an Exception, so that the library does not handle it as a failure."""

    def __init__(self, request: requests.PreparedRequest):
        super().__init__()
        self.request = request


class RequestsBridge(BaseAdapter):
    """Lets a library written for `requests` work over our own HTTP session.

    `requests` blocks until each answer arrives, which is not possible on mobile. Here the
    library is stopped when it needs an answer, the request is sent without blocking, and
    the same call is repeated with the answers it already has. Nothing is sent twice.
    """

    def __init__(self, http: HttpSession):
        super().__init__()
        self._http = http
        self._answers = iter(())
        self.session = requests.Session()
        self.session.trust_env = False
        self.session.mount("https://", self)

    async def run(self, call: Callable[[], T]) -> T:
        answers = []
        while True:
            self._answers = iter(answers)
            try:
                return call()
            except _AnswerNeeded as needed:
                answers.append(await self._fetch(needed.request))

    def send(self, request: requests.PreparedRequest, **_) -> requests.Response:
        answer = next(self._answers, None)
        if answer is None:
            raise _AnswerNeeded(request)
        if isinstance(answer, Exception):
            raise answer
        response, cookies = answer
        for cookie in cookies:
            self.session.cookies.set_cookie(cookie)
        return response

    def close(self) -> None:
        pass

    async def _fetch(
        self, request: requests.PreparedRequest
    ) -> tuple[requests.Response, list] | requests.RequestException:
        # The cookies are kept by the session of the library
        self._http.clear_cookies()
        try:
            answer = await self._http.request(
                request.method,
                request.url,
                headers={
                    name: value
                    for name, value in request.headers.items()
                    if name.lower() not in _OWN_HEADERS
                },
                content=request.body,
            )
            body = await answer.read()
        except httpx.TransportError as e:
            return requests.ConnectionError(str(e))

        response = requests.Response()
        response.request = request
        response.url = request.url
        response.status_code = answer.status
        response.headers.update(answer.headers)
        response.encoding = get_encoding_from_headers(response.headers)
        response._content = body
        return response, list(self._http.cookie_jar)
