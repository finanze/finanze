import base64
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple
from uuid import uuid4

import httpx
from application.ports.external_entity_fetcher import (
    ExternalEntityFetcher,
)
from dateutil.tz import tzlocal
from domain.dezimal import Dezimal
from domain.entity import EntityType
from domain.exception.exceptions import (
    ExternalEntityFailed,
    ExternalEntityLinkError,
    ExternalEntityLinkExpired,
    ExternalEntityNoAccounts,
    ExternalEntityNotFound,
    ExternalIntegrationRequired,
    ProviderInstitutionNotFound,
    ProviderPsuTypeNotSupported,
    TooManyRequests,
)
from domain.external_entity import (
    ExternalEntityConnectionResult,
    ExternalEntityFetchRequest,
    ExternalEntityLinkCompletion,
    ExternalEntityLoginRequest,
    ExternalEntitySetupResponseCode,
    ExternalEntityTxFetchRequest,
    ProviderExternalEntityDetails,
    PsuType,
)
from domain.external_integration import (
    EnabledExternalIntegrations,
    ExternalIntegrationId,
)
from domain.global_position import (
    Account,
    Accounts,
    AccountType,
    GlobalPosition,
    ProductType,
)
from domain.transactions import Transactions
from infrastructure.client.entity.financial.psd2.psd2_transactions import (
    map_enablebanking_transaction,
)
from infrastructure.client.financial.enablebanking.enablebanking_client import (
    EnableBankingClient,
)

MAX_CONSENT_VALIDITY_SECONDS = 90 * 24 * 60 * 60
CONSENT_VALIDITY_MARGIN_SECONDS = 60 * 60
MAX_TRANSACTION_PAGES = 50
FALLBACK_HISTORY_DAYS = 89

ACCOUNT_TYPE_MAP = {
    "CACC": AccountType.CHECKING,
    "SVGS": AccountType.SAVINGS,
    "CASH": AccountType.CHECKING,
    "ONDP": AccountType.CHECKING,
    "MGLD": AccountType.CHECKING,
    "MOMA": AccountType.CHECKING,
    "TRAS": AccountType.BROKERAGE,
}

BALANCE_TYPE_PREFERENCE = ["CLAV", "ITAV", "CLBD", "XPCD", "OTHR"]
PSU_TYPE_VALUES = {psu_type.value for psu_type in PsuType}


def _build_auth_state(external_entity_id: str, completion_url: Optional[str]) -> str:
    if not completion_url:
        return external_entity_id
    encoded = (
        base64.urlsafe_b64encode(completion_url.encode("utf-8"))
        .decode("ascii")
        .rstrip("=")
    )
    return f"{external_entity_id}~{encoded}"


class EnableBankingFetcher(ExternalEntityFetcher):
    def __init__(self, client: EnableBankingClient):
        self._client = client
        self._log = logging.getLogger(__name__)

    async def setup(self, integrations: EnabledExternalIntegrations):
        if not integrations or ExternalIntegrationId.ENABLE_BANKING not in integrations:
            raise ExternalIntegrationRequired([ExternalIntegrationId.ENABLE_BANKING])

        client_credentials = integrations[ExternalIntegrationId.ENABLE_BANKING]
        await self._client.authenticate(client_credentials)

    async def create_or_link(
        self, request: ExternalEntityLoginRequest
    ) -> ExternalEntityConnectionResult:
        external_entity = request.external_entity

        aspsp = await self._resolve_aspsp(request, external_entity)
        if not aspsp:
            raise ProviderInstitutionNotFound()

        if external_entity.provider_instance_id and not request.relink:
            try:
                if await self.is_linked(external_entity.provider_instance_id):
                    return ExternalEntityConnectionResult(
                        ExternalEntitySetupResponseCode.ALREADY_LINKED
                    )
            except Exception:
                pass

        valid_until = self._compute_valid_until(aspsp)
        psu_type = self._resolve_psu_type(
            request.psu_type,
            (external_entity.payload or {}).get("psu_type"),
            aspsp.get("psu_types"),
        )
        auth = await self._client.start_auth(
            aspsp_name=aspsp["name"],
            aspsp_country=aspsp["country"],
            state=_build_auth_state(str(external_entity.id), request.completion_url),
            valid_until=valid_until,
            psu_type=psu_type.value,
        )

        authorization_id = auth.get("authorization_id")
        payload = {
            "aspsp": {"name": aspsp["name"], "country": aspsp["country"]},
            "authorization_id": authorization_id,
            "psu_type": psu_type.value,
        }

        return ExternalEntityConnectionResult(
            ExternalEntitySetupResponseCode.CONTINUE_WITH_LINK,
            auth.get("url"),
            authorization_id,
            payload,
        )

    async def complete_link(
        self, external_entity, callback_payload: dict
    ) -> ExternalEntityLinkCompletion:
        code = callback_payload.get("code")
        if not code:
            raise ExternalEntityLinkError(details="Missing authorization code")

        try:
            session = await self._client.create_session(code)
        except httpx.HTTPStatusError as e:
            self._log.error(
                "Failed to create Enable Banking session: %s",
                e.response.status_code,
            )
            raise ExternalEntityLinkError(
                details="Failed to complete authorization"
            ) from e

        session_id = session.get("session_id")
        accounts = self._map_session_accounts(session.get("accounts") or [])
        if not self._has_shared_accounts(accounts):
            self._log.warning("Enable Banking session has no accounts, discarding it")
            await self._discard_session(session_id)
            raise ExternalEntityNoAccounts()

        aspsp = session.get("aspsp") or (external_entity.payload or {}).get("aspsp")
        valid_until = (session.get("access") or {}).get("valid_until")
        psu_type = (
            session.get("psu_type")
            or (external_entity.payload or {}).get("psu_type")
            or PsuType.PERSONAL.value
        )

        payload = {
            "accounts": accounts,
            "aspsp": aspsp,
            "valid_until": valid_until,
            "psu_type": psu_type,
        }

        return ExternalEntityLinkCompletion(
            linked=True,
            provider_instance_id=session_id,
            payload=payload,
        )

    @staticmethod
    def _has_shared_accounts(accounts: list[dict]) -> bool:
        return any(account.get("uid") for account in accounts)

    async def _discard_session(self, session_id: Optional[str]):
        if not session_id:
            return
        try:
            await self._client.delete_session(session_id)
        except Exception as e:
            self._log.warning("Could not delete Enable Banking session: %s", e)

    async def unlink(self, provider_instance_id: str):
        try:
            await self._client.delete_session(provider_instance_id)
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                raise ExternalEntityNotFound() from e
            raise

    async def is_linked(self, provider_instance_id: str) -> bool:
        try:
            session = await self._client.get_session(provider_instance_id)
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (404, 410):
                return False
            raise
        return session.get("status") == "AUTHORIZED"

    async def get_entity(
        self, provider_entity_id: str
    ) -> Optional[ProviderExternalEntityDetails]:
        country, name = self._parse_institution_id(provider_entity_id)
        if not country or not name:
            return None

        aspsp = await self._find_aspsp(country, name)
        if not aspsp:
            return None

        return self._map_aspsp(aspsp, country)

    async def get_entities(self, **kwargs) -> list[ProviderExternalEntityDetails]:
        country = kwargs.get("country")
        aspsps = await self._client.get_aspsps(country)
        return [self._map_aspsp(aspsp, country) for aspsp in aspsps]

    async def global_position(
        self, request: ExternalEntityFetchRequest
    ) -> GlobalPosition:
        payload = request.external_entity.payload or {}
        raw_accounts = payload.get("accounts", [])
        aspsp = payload.get("aspsp") or {}
        institution_name = aspsp.get("name") or "unknown"
        account_count = len(raw_accounts)

        accounts: list[Account] = []

        if not self._has_shared_accounts(raw_accounts):
            self._log.warning(
                "Enable Banking shares no accounts for institution %s",
                institution_name,
            )
            raise ExternalEntityNoAccounts()

        for account_index, raw_account in enumerate(raw_accounts, start=1):
            uid = raw_account.get("uid")
            if not uid:
                self._log.warning(
                    "Enable Banking account %d/%d for institution %s has no UID",
                    account_index,
                    account_count,
                    institution_name,
                )
                continue

            try:
                balances = await self._client.get_account_balances(uid)
            except httpx.HTTPStatusError as e:
                code = e.response.status_code
                if code in (401, 403, 410):
                    raise ExternalEntityLinkExpired() from e
                elif code == 429:
                    raise TooManyRequests() from e
                else:
                    raise ExternalEntityFailed() from e

            balance_entries = balances.get("balances") or []
            balance_types = [
                entry.get("balance_type")
                for entry in balance_entries
                if entry.get("balance_type")
            ]
            balance = self._select_balance(balance_entries)
            cat = (raw_account.get("cash_account_type") or "CACC").upper()
            if not balance:
                self._log.error(
                    "Enable Banking returned no usable balance for institution %s account %d/%d "
                    "(cash account type %s, balance count %d, balance types %s)",
                    institution_name,
                    account_index,
                    account_count,
                    cat,
                    len(balance_entries),
                    balance_types,
                )
                continue

            amount = balance.get("balance_amount", {})
            balance_type = balance.get("balance_type") or "unknown"
            currency = amount.get("currency") or raw_account.get("currency")
            self._log.debug(
                "Enable Banking balance for institution %s account %d/%d "
                "(cash account type %s, balance count %d, balance types %s, "
                "selected type %s, amount present %s, currency present %s)",
                institution_name,
                account_index,
                account_count,
                cat,
                len(balance_entries),
                balance_types,
                balance_type,
                amount.get("amount") is not None,
                bool(currency),
            )
            if not currency:
                self._log.error(
                    "Enable Banking balance has no currency for institution %s "
                    "account %d/%d (cash account type %s, balance type %s)",
                    institution_name,
                    account_index,
                    account_count,
                    cat,
                    balance_type,
                )
                continue

            acc_type = ACCOUNT_TYPE_MAP.get(cat, AccountType.CHECKING)

            account = Account(
                id=uuid4(),
                total=Dezimal(str(amount.get("amount", "0"))),
                currency=currency,
                type=acc_type,
                name=raw_account.get("name"),
                iban=raw_account.get("iban"),
            )
            accounts.append(account)

        products = {ProductType.ACCOUNT: Accounts(accounts)}

        return GlobalPosition(id=uuid4(), entity=request.entity, products=products)

    async def transactions(self, request: ExternalEntityTxFetchRequest) -> Transactions:
        payload = request.external_entity.payload or {}
        raw_accounts = payload.get("accounts", [])
        if not self._has_shared_accounts(raw_accounts):
            raise ExternalEntityNoAccounts()

        account_txs = []
        for raw_account in raw_accounts:
            uid = raw_account.get("uid")
            if not uid:
                continue
            account_key = raw_account.get("iban") or uid
            raw_txs = await self._fetch_account_transactions(uid, request.from_date)
            for raw_tx in raw_txs:
                tx = map_enablebanking_transaction(
                    raw_tx, account_key, request.entity, raw_account.get("iban")
                )
                if tx and tx.ref not in request.registered_txs:
                    account_txs.append(tx)
        return Transactions(investment=[], account=account_txs)

    async def _fetch_account_transactions(self, uid: str, from_date) -> list[dict]:
        try:
            return await self._fetch_transaction_pages(uid, from_date)
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            fallback_date = (
                datetime.now(tzlocal()) - timedelta(days=FALLBACK_HISTORY_DAYS)
            ).date()
            if code in (400, 422) and from_date < fallback_date:
                self._log.warning(
                    "Enable Banking rejected the transactions period, retrying with a shorter one"
                )
                try:
                    return await self._fetch_transaction_pages(uid, fallback_date)
                except httpx.HTTPStatusError as retry_error:
                    raise ExternalEntityFailed() from retry_error
            if code == 429:
                raise TooManyRequests() from e
            raise ExternalEntityFailed() from e

    async def _fetch_transaction_pages(self, uid: str, from_date) -> list[dict]:
        raw_txs = []
        continuation_key = None
        for _ in range(MAX_TRANSACTION_PAGES):
            page = await self._client.get_account_transactions(
                uid, from_date.isoformat(), continuation_key
            )
            raw_txs += page.get("transactions") or []
            continuation_key = page.get("continuation_key")
            if not continuation_key:
                break
        return raw_txs

    async def _resolve_aspsp(
        self, request: ExternalEntityLoginRequest, external_entity
    ) -> Optional[dict]:
        if request.institution_id:
            country, name = self._parse_institution_id(request.institution_id)
        elif external_entity.payload and external_entity.payload.get("aspsp"):
            stored = external_entity.payload["aspsp"]
            country, name = stored.get("country"), stored.get("name")
        else:
            raise ValueError(
                "Either institution_id or external_entity must be provided"
            )

        if not country or not name:
            return None

        aspsp = await self._find_aspsp(country, name)
        if aspsp:
            return aspsp
        return {"name": name, "country": country}

    async def _find_aspsp(self, country: str, name: str) -> Optional[dict]:
        aspsps = await self._client.get_aspsps(country)
        for aspsp in aspsps:
            if aspsp.get("name") == name:
                return aspsp
        return None

    def _compute_valid_until(self, aspsp: dict) -> str:
        maximum = aspsp.get("maximum_consent_validity")
        if isinstance(maximum, int) and maximum > 0:
            seconds = min(maximum, MAX_CONSENT_VALIDITY_SECONDS)
        else:
            seconds = MAX_CONSENT_VALIDITY_SECONDS
        # The provider rejects anything past its own "now" + maximum, so leave room
        # for a fast local clock. UTC avoids an extra hour when the clocks change.
        seconds -= min(CONSENT_VALIDITY_MARGIN_SECONDS, seconds // 10)
        valid_until = datetime.now(timezone.utc) + timedelta(seconds=seconds)
        return valid_until.isoformat()

    @staticmethod
    def _resolve_psu_type(
        requested: Optional[PsuType],
        stored: Optional[str],
        listed: Optional[list[str]],
    ) -> PsuType:
        supported = {PsuType(t) for t in (listed or []) if t in PSU_TYPE_VALUES}
        if requested:
            psu_type = PsuType(requested)
        elif stored:
            psu_type = PsuType(stored)
        elif len(supported) == 1:
            psu_type = next(iter(supported))
        else:
            psu_type = PsuType.PERSONAL
        if supported and psu_type not in supported:
            raise ProviderPsuTypeNotSupported()
        return psu_type

    @staticmethod
    def _parse_institution_id(
        institution_id: str,
    ) -> Tuple[Optional[str], Optional[str]]:
        if ":" not in institution_id:
            return None, None
        country, name = institution_id.split(":", 1)
        return country, name

    @staticmethod
    def _map_aspsp(
        aspsp: dict, country: Optional[str]
    ) -> ProviderExternalEntityDetails:
        aspsp_country = aspsp.get("country") or country
        name = aspsp.get("name")
        return ProviderExternalEntityDetails(
            id=f"{aspsp_country}:{name}",
            name=name,
            bic=aspsp.get("bic") or "",
            type=EntityType.FINANCIAL_INSTITUTION,
            icon=aspsp.get("logo"),
            psu_types=aspsp.get("psu_types") or None,
        )

    @staticmethod
    def _map_session_accounts(raw_accounts: list[dict]) -> list[dict]:
        accounts = []
        for account in raw_accounts:
            account_id = account.get("account_id") or {}
            accounts.append(
                {
                    "uid": account.get("uid"),
                    "currency": account.get("currency"),
                    "name": account.get("name"),
                    "iban": account_id.get("iban"),
                    "cash_account_type": account.get("cash_account_type"),
                }
            )
        return accounts

    @staticmethod
    def _select_balance(balances: list[dict]) -> Optional[dict]:
        if not balances:
            return None
        by_type = {}
        for balance in balances:
            btype = balance.get("balance_type")
            if btype and btype not in by_type:
                by_type[btype] = balance
        for preferred in BALANCE_TYPE_PREFERENCE:
            if preferred in by_type:
                return by_type[preferred]
        return balances[0]
