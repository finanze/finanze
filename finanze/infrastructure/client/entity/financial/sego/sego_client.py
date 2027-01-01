import logging
import re
from datetime import datetime
from typing import Optional

import httpx

from aiocache import cached, Cache
from dateutil.tz import tzlocal

from domain.entity_login import (
    LoginResultCode,
    EntityLoginResult,
    EntitySession,
    LoginOptions,
)
from domain.public_keychain import PublicKeychain
from infrastructure.client.http.http_session import get_http_session
from infrastructure.client.http.http_response import HttpResponse

EXPIRATION_DATETIME_REGEX = r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.?\d{0,6})\d*(.*)$"


PROJECTS_LIMIT = 1000


def _rows(response: dict | list | None) -> list[dict]:
    if response and isinstance(response, dict):
        response = response["list"]
    return response or []


def _parse_expiration_datetime(expiration: str) -> Optional[datetime]:
    match = re.match(EXPIRATION_DATETIME_REGEX, expiration)
    if match:
        truncated_date_string = match.group(1) + match.group(2)
        format_code = "%Y-%m-%dT%H:%M:%S.%f%z"
        try:
            return datetime.strptime(truncated_date_string, format_code)
        except ValueError:
            return None
    return None


class SegoAPIClient:
    BASE_URL = "https://api.segofinance.com"

    def __init__(self):
        self._headers = {}
        self._log = logging.getLogger(__name__)
        self._session = get_http_session()
        self._api_key: Optional[str] = None

    async def _execute_request(
        self, path: str, method: str, body: dict | None, raw: bool = False
    ) -> dict | HttpResponse:
        response = await self._session.request(
            method, self.BASE_URL + path, json=body, headers=self._headers
        )

        if raw:
            return response

        if response.ok:
            return await response.json()

        body_text = await response.text()
        self._log.error("Error Response Body:" + body_text)
        response.raise_for_status()
        return {}

    async def _get_request(self, path: str) -> dict:
        return await self._execute_request(path, "GET", body=None)

    async def _post_request(
        self, path: str, body: dict, raw: bool = False
    ) -> dict | HttpResponse:
        return await self._execute_request(path, "POST", body=body, raw=raw)

    def _init_session(self):
        self._headers = {}
        self._headers["Content-Type"] = "application/json"
        if self._api_key:
            self._headers["Ocp-Apim-Subscription-Key"] = self._api_key
        self._headers["User-Agent"] = (
            "Mozilla/5.0 (Linux; Android 11; moto g(20)) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/95.0.4638.74 Mobile Safari/537.36"
        )

    async def login(
        self,
        username: str,
        password: str,
        login_options: LoginOptions,
        code: str = None,
        session: Optional[EntitySession] = None,
        keychain: Optional[PublicKeychain] = None,
    ) -> EntityLoginResult:
        if keychain:
            entry = keychain.get("SEGO_KEY")
            if entry:
                self._api_key = entry.decode()

        self._init_session()

        now = datetime.now(tzlocal())

        if session and not login_options.force_new_session and now < session.expiration:
            self._inject_session(session)
            if await self._resumable_session():
                self._log.debug("Resuming session")
                return EntityLoginResult(LoginResultCode.RESUMED)

        if not code and login_options.avoid_new_login:
            return EntityLoginResult(LoginResultCode.NOT_LOGGED)

        request = {
            "codigoTFA": code or None,
            "isCodigoEnviado": bool(code),
            "isCodigoVerificado": False,
            "waitingTime": None,
            "email": username,
            "password": password,
        }

        response = await self._post_request(
            "/core/v1/Login/Inversor", body=request, raw=True
        )

        if response.ok:
            response_body = await response.json()
            if response_body["isCodigoEnviado"]:
                return EntityLoginResult(LoginResultCode.CODE_REQUESTED)

            if "token" not in response_body:
                return EntityLoginResult(
                    LoginResultCode.UNEXPECTED_ERROR,
                    message="Token not found in response",
                )

            sess_created_at = datetime.now(tzlocal())
            sess_expiration = _parse_expiration_datetime(
                response_body.get("expirationDate")
            )
            session_payload = {"token": response_body["token"]}
            new_session = EntitySession(
                creation=sess_created_at,
                expiration=sess_expiration,
                payload=session_payload,
            )

            self._inject_session(new_session)

            return EntityLoginResult(LoginResultCode.CREATED, session=new_session)

        elif response.status == 400:
            if code:
                return EntityLoginResult(LoginResultCode.INVALID_CODE)
            else:
                return EntityLoginResult(LoginResultCode.INVALID_CREDENTIALS)

        else:
            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR,
                message=f"Got unexpected response code {response.status}",
            )

    async def _resumable_session(self) -> bool:
        try:
            await self.get_wallet()
        except httpx.HTTPStatusError:
            return False
        else:
            return True

    def _inject_session(self, session: EntitySession):
        self._headers["Authorization"] = "Bearer " + session.payload["token"]

    @cached(cache=Cache.MEMORY, ttl=120)
    async def get_user(self):
        return await self._get_request("/core/v1/InformacionBasica")

    @cached(cache=Cache.MEMORY, ttl=120)
    async def get_wallet(self):
        return await self._get_request("/core/v1/wallet")

    @cached(cache=Cache.MEMORY, ttl=120)
    async def get_investments(self, states: set[str] = frozenset([])):
        states = list(states)

        request = {
            "tipoEstadoOperacionCodigoArray": states,
            "tipoEstadoRondaCodigo": "",
            "tipoOperacionCodigoArray": [],
            "empresaDeudoraId": 0,
            "order": "",
            "orderColumn": "",
            "limit": 1000,
            "page": 0,
        }
        return (
            await self._post_request("/factoring/v1/Inversiones/Filter", body=request)
        )["list"]

    @cached(cache=Cache.MEMORY, ttl=120)
    async def get_pending_investments(self):
        return await self._get_request("/factoring/v1/Inversiones/Pendientes")

    @cached(cache=Cache.MEMORY, ttl=120)
    async def get_movements(self, page: int = 1, limit: int = 100):
        if limit > 100:
            raise ValueError("Limit cannot be greater than 100")

        params = f"?page={page}&limit=100"
        return await self._get_request(f"/core/v1/Wallet/Transactions{params}")

    @cached(cache=Cache.MEMORY, ttl=120)
    async def get_venture_investments(self) -> list[dict]:
        request = {
            "page": 0,
            "limit": PROJECTS_LIMIT,
            "order": "DESC",
            "nombreProyecto": None,
            "tiposProyecto": [],
            "tiposEstadoProyecto": [],
            "borrarFiltros": False,
        }
        return _rows(
            await self._post_request("/venture/v1/Inversiones/Filter", body=request)
        )

    @cached(cache=Cache.MEMORY, ttl=120)
    async def get_venture_investment(self, slug: str) -> dict:
        return await self._get_request(f"/venture/v1/Inversiones/Proyectos/{slug}")

    @cached(cache=Cache.MEMORY, ttl=120)
    async def get_venture_repayments(self, project_id: int) -> list[dict]:
        return await self._get_venture_returns("Principales", project_id)

    @cached(cache=Cache.MEMORY, ttl=120)
    async def get_venture_interests(self, project_id: int) -> list[dict]:
        return await self._get_venture_returns("Beneficios", project_id)

    async def _get_venture_returns(self, kind: str, project_id: int) -> list[dict]:
        response = await self._post_request(
            f"/venture/v1/Devoluciones/{kind}", body={"proyectoId": project_id}
        )
        return (response["inversionesGanancias"] or []) if response else []

    @cached(cache=Cache.MEMORY, ttl=120)
    async def get_creative_investments(self) -> list[dict]:
        request = {
            "page": 0,
            "limit": PROJECTS_LIMIT,
            "tipoEstadoRondaId": "",
            "columnName": "vencimiento",
            "order": "asc",
        }
        return _rows(
            await self._post_request(
                "/audiovisual/Inversiones/MisInversiones", body=request
            )
        )

    @cached(cache=Cache.MEMORY, ttl=120)
    async def get_creative_returns(self, project_id: int) -> list[dict]:
        return _rows(await self._get_request(f"/audiovisual/Devoluciones/{project_id}"))

    @cached(cache=Cache.MEMORY, ttl=120)
    async def get_real_estate_investments(self) -> list[dict]:
        request = {
            "page": 0,
            "limit": PROJECTS_LIMIT,
            "order": "DESC",
            "tipoEstadoRondaId": None,
            "busqueda": None,
        }
        return _rows(
            await self._post_request("/realestate/v2/Inversiones/Filter", body=request)
        )

    @cached(cache=Cache.MEMORY, ttl=120)
    async def get_real_estate_returns(self) -> list[dict]:
        """The previous version of the list, the only one that tells when a
        project was returned and what it earned."""
        request = {"order": "DESC", "limit": PROJECTS_LIMIT}
        return _rows(
            await self._post_request("/realestate/v1/Inversiones/Filter", body=request)
        )
