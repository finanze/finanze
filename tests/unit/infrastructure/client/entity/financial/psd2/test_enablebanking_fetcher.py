import base64
import os
import time
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from domain.entity import Entity, EntityOrigin, EntityType
from domain.exception.exceptions import (
    ExternalEntityLinkError,
    ExternalEntityNoAccounts,
    ExternalIntegrationRequired,
    ProviderPsuTypeNotSupported,
)
from domain.external_entity import (
    ExternalEntity,
    ExternalEntityFetchRequest,
    ExternalEntityLoginRequest,
    ExternalEntityStatus,
    ExternalEntitySetupResponseCode,
    ExternalEntityTxFetchRequest,
    PsuType,
)
from domain.external_integration import ExternalIntegrationId
from domain.global_position import AccountType, ProductType
from infrastructure.client.entity.financial.psd2.enablebanking_fetcher import (
    EnableBankingFetcher,
)


def _make_fetcher():
    client = MagicMock()
    fetcher = EnableBankingFetcher(client)
    return fetcher, client


def _external_entity(**kwargs):
    defaults = dict(
        id=uuid4(),
        entity_id=uuid4(),
        status=ExternalEntityStatus.UNLINKED,
        provider=ExternalIntegrationId.ENABLE_BANKING,
    )
    defaults.update(kwargs)
    return ExternalEntity(**defaults)


class TestSetup:
    @pytest.mark.asyncio
    async def test_setup_requires_integration(self):
        fetcher, _ = _make_fetcher()
        with pytest.raises(ExternalIntegrationRequired):
            await fetcher.setup({})

    @pytest.mark.asyncio
    async def test_setup_calls_client(self):
        fetcher, client = _make_fetcher()
        client.authenticate = AsyncMock()
        credentials = {"application_id": "a", "private_key": "k"}
        await fetcher.setup({ExternalIntegrationId.ENABLE_BANKING: credentials})
        client.authenticate.assert_awaited_once_with(credentials)


class TestGetEntities:
    @pytest.mark.asyncio
    async def test_maps_aspsps(self):
        fetcher, client = _make_fetcher()
        client.get_aspsps = AsyncMock(
            return_value=[
                {
                    "name": "Bank",
                    "country": "ES",
                    "bic": "BANKESMM",
                    "logo": "https://logo",
                }
            ]
        )

        entities = await fetcher.get_entities(country="ES")

        assert len(entities) == 1
        assert entities[0].id == "ES:Bank"
        assert entities[0].name == "Bank"
        assert entities[0].bic == "BANKESMM"
        assert entities[0].type == EntityType.FINANCIAL_INSTITUTION
        assert entities[0].icon == "https://logo"

    @pytest.mark.asyncio
    async def test_get_entity_parses_id(self):
        fetcher, client = _make_fetcher()
        client.get_aspsps = AsyncMock(
            return_value=[{"name": "Bank", "country": "ES", "logo": "l"}]
        )

        entity = await fetcher.get_entity("ES:Bank")

        assert entity is not None
        assert entity.name == "Bank"


class TestCreateOrLink:
    @pytest.mark.asyncio
    async def test_returns_continue_with_link(self):
        fetcher, client = _make_fetcher()
        client.get_aspsps = AsyncMock(
            return_value=[
                {"name": "Bank", "country": "ES", "maximum_consent_validity": 7776000}
            ]
        )
        client.start_auth = AsyncMock(
            return_value={"url": "https://auth", "authorization_id": "auth-1"}
        )

        request = ExternalEntityLoginRequest(
            external_entity=_external_entity(),
            institution_id="ES:Bank",
        )

        result = await fetcher.create_or_link(request)

        assert result.code == ExternalEntitySetupResponseCode.CONTINUE_WITH_LINK
        assert result.link == "https://auth"
        assert result.provider_instance_id == "auth-1"
        assert result.payload["aspsp"] == {"name": "Bank", "country": "ES"}
        client.start_auth.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_state_is_plain_entity_id_without_completion_url(self):
        fetcher, client = _make_fetcher()
        client.get_aspsps = AsyncMock(
            return_value=[
                {"name": "Bank", "country": "ES", "maximum_consent_validity": 7776000}
            ]
        )
        client.start_auth = AsyncMock(
            return_value={"url": "https://auth", "authorization_id": "auth-1"}
        )

        external_entity = _external_entity()
        request = ExternalEntityLoginRequest(
            external_entity=external_entity,
            institution_id="ES:Bank",
        )

        await fetcher.create_or_link(request)

        assert client.start_auth.await_args.kwargs["state"] == str(external_entity.id)

    @pytest.mark.asyncio
    async def test_state_encodes_completion_url_when_present(self):
        fetcher, client = _make_fetcher()
        client.get_aspsps = AsyncMock(
            return_value=[
                {"name": "Bank", "country": "ES", "maximum_consent_validity": 7776000}
            ]
        )
        client.start_auth = AsyncMock(
            return_value={"url": "https://auth", "authorization_id": "auth-1"}
        )

        external_entity = _external_entity()
        completion_url = "https://my-host.example/#/entities"
        request = ExternalEntityLoginRequest(
            external_entity=external_entity,
            institution_id="ES:Bank",
            completion_url=completion_url,
        )

        await fetcher.create_or_link(request)

        state = client.start_auth.await_args.kwargs["state"]
        entity_part, _, encoded = state.partition("~")
        assert entity_part == str(external_entity.id)
        assert encoded != ""

        padding = "=" * (-len(encoded) % 4)
        decoded = base64.urlsafe_b64decode(encoded + padding).decode("utf-8")
        assert decoded == completion_url


class TestCompleteLink:
    @pytest.mark.asyncio
    async def test_creates_session_and_returns_accounts(self):
        fetcher, client = _make_fetcher()
        client.create_session = AsyncMock(
            return_value={
                "session_id": "sess-1",
                "accounts": [
                    {
                        "uid": "acc-uid",
                        "currency": "EUR",
                        "name": "Main",
                        "account_id": {"iban": "ES123"},
                        "cash_account_type": "CACC",
                    }
                ],
                "aspsp": {"name": "Bank", "country": "ES"},
                "access": {"valid_until": "2024-01-01T00:00:00+00:00"},
            }
        )

        completion = await fetcher.complete_link(
            _external_entity(payload={"aspsp": {"name": "Bank", "country": "ES"}}),
            {"code": "code-1"},
        )

        assert completion.linked is True
        assert completion.provider_instance_id == "sess-1"
        accounts = completion.payload["accounts"]
        assert accounts[0]["uid"] == "acc-uid"
        assert accounts[0]["iban"] == "ES123"
        assert completion.payload["valid_until"] == "2024-01-01T00:00:00+00:00"

    @pytest.mark.asyncio
    async def test_missing_code_raises(self):
        fetcher, _ = _make_fetcher()
        with pytest.raises(ExternalEntityLinkError):
            await fetcher.complete_link(_external_entity(), {})

    @pytest.mark.asyncio
    @pytest.mark.parametrize("accounts", [[], None, [{"currency": "EUR"}]])
    async def test_rejects_session_without_shared_accounts(self, accounts):
        fetcher, client = _make_fetcher()
        client.create_session = AsyncMock(
            return_value={"session_id": "sess-1", "accounts": accounts}
        )
        client.delete_session = AsyncMock()

        with pytest.raises(ExternalEntityNoAccounts):
            await fetcher.complete_link(_external_entity(), {"code": "code-1"})

        client.delete_session.assert_awaited_once_with("sess-1")

    @pytest.mark.asyncio
    async def test_reports_missing_accounts_when_the_session_cannot_be_deleted(self):
        fetcher, client = _make_fetcher()
        client.create_session = AsyncMock(
            return_value={"session_id": "sess-1", "accounts": []}
        )
        client.delete_session = AsyncMock(side_effect=RuntimeError("down"))

        with pytest.raises(ExternalEntityNoAccounts):
            await fetcher.complete_link(_external_entity(), {"code": "code-1"})


class TestConsentValidity:
    MAXIMUM = 90 * 24 * 60 * 60

    async def _requested_until(self, maximum):
        fetcher, client = _make_fetcher()
        aspsp = {"name": "Bank", "country": "ES", "maximum_consent_validity": maximum}
        client.get_aspsps = AsyncMock(return_value=[aspsp])
        client.start_auth = AsyncMock(
            return_value={"url": "https://auth", "authorization_id": "auth-1"}
        )
        await fetcher.create_or_link(
            ExternalEntityLoginRequest(
                external_entity=_external_entity(), institution_id="ES:Bank"
            )
        )
        return datetime.fromisoformat(
            client.start_auth.await_args.kwargs["valid_until"]
        )

    @pytest.mark.asyncio
    async def test_leaves_room_for_a_fast_local_clock(self):
        valid_until = await self._requested_until(self.MAXIMUM)

        remaining = valid_until - datetime.now(timezone.utc)
        assert valid_until.utcoffset() == timedelta(0)
        assert timedelta(days=89) < remaining
        assert remaining <= timedelta(seconds=self.MAXIMUM) - timedelta(minutes=59)

    @pytest.mark.asyncio
    async def test_keeps_most_of_a_short_consent(self):
        valid_until = await self._requested_until(3600)

        remaining = (valid_until - datetime.now(timezone.utc)).total_seconds()
        assert 3200 < remaining <= 3240

    @pytest.mark.asyncio
    async def test_does_not_exceed_the_maximum_across_a_clock_change(self, monkeypatch):
        module = "infrastructure.client.entity.financial.psd2.enablebanking_fetcher"
        now = datetime(2026, 9, 1, 10, 0, tzinfo=timezone.utc)

        class FrozenDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                return now.astimezone(tz)

        monkeypatch.setitem(os.environ, "TZ", "Europe/Madrid")
        time.tzset()
        try:
            monkeypatch.setattr(f"{module}.datetime", FrozenDatetime)
            valid_until = await self._requested_until(self.MAXIMUM)
        finally:
            monkeypatch.undo()
            time.tzset()

        assert (valid_until - now).total_seconds() <= self.MAXIMUM


class TestPsuType:
    @staticmethod
    def _aspsp(**extra):
        return {
            "name": "Bank",
            "country": "ES",
            "maximum_consent_validity": 7776000,
            **extra,
        }

    @pytest.mark.asyncio
    async def test_defaults_to_personal_when_bank_lists_no_types(self):
        fetcher, client = _make_fetcher()
        client.get_aspsps = AsyncMock(return_value=[self._aspsp()])
        client.start_auth = AsyncMock(
            return_value={"url": "https://auth", "authorization_id": "auth-1"}
        )

        result = await fetcher.create_or_link(
            ExternalEntityLoginRequest(
                external_entity=_external_entity(), institution_id="ES:Bank"
            )
        )

        assert client.start_auth.await_args.kwargs["psu_type"] == "personal"
        assert result.payload["psu_type"] == "personal"

    @pytest.mark.asyncio
    async def test_sends_requested_type_and_stores_it(self):
        fetcher, client = _make_fetcher()
        client.get_aspsps = AsyncMock(
            return_value=[self._aspsp(psu_types=["personal", "business"])]
        )
        client.start_auth = AsyncMock(
            return_value={"url": "https://auth", "authorization_id": "auth-1"}
        )

        result = await fetcher.create_or_link(
            ExternalEntityLoginRequest(
                external_entity=_external_entity(),
                institution_id="ES:Bank",
                psu_type=PsuType.BUSINESS,
            )
        )

        assert client.start_auth.await_args.kwargs["psu_type"] == "business"
        assert result.payload["psu_type"] == "business"

    @pytest.mark.asyncio
    async def test_auto_selects_the_only_listed_type(self):
        fetcher, client = _make_fetcher()
        client.get_aspsps = AsyncMock(
            return_value=[self._aspsp(psu_types=["business"])]
        )
        client.start_auth = AsyncMock(
            return_value={"url": "https://auth", "authorization_id": "auth-1"}
        )

        result = await fetcher.create_or_link(
            ExternalEntityLoginRequest(
                external_entity=_external_entity(), institution_id="ES:Bank"
            )
        )

        assert client.start_auth.await_args.kwargs["psu_type"] == "business"
        assert result.payload["psu_type"] == "business"

    @pytest.mark.asyncio
    async def test_rejects_requested_type_not_listed_by_bank(self):
        fetcher, client = _make_fetcher()
        client.get_aspsps = AsyncMock(
            return_value=[self._aspsp(psu_types=["business"])]
        )
        client.start_auth = AsyncMock()

        with pytest.raises(ProviderPsuTypeNotSupported):
            await fetcher.create_or_link(
                ExternalEntityLoginRequest(
                    external_entity=_external_entity(),
                    institution_id="ES:Bank",
                    psu_type=PsuType.PERSONAL,
                )
            )

        client.start_auth.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_relink_reuses_stored_type(self):
        fetcher, client = _make_fetcher()
        client.get_aspsps = AsyncMock(
            return_value=[self._aspsp(psu_types=["personal", "business"])]
        )
        client.start_auth = AsyncMock(
            return_value={"url": "https://auth", "authorization_id": "auth-2"}
        )
        external_entity = _external_entity(
            provider_instance_id="sess-1",
            payload={
                "aspsp": {"name": "Bank", "country": "ES"},
                "psu_type": "business",
            },
        )

        result = await fetcher.create_or_link(
            ExternalEntityLoginRequest(external_entity=external_entity, relink=True)
        )

        assert client.start_auth.await_args.kwargs["psu_type"] == "business"
        assert result.payload["psu_type"] == "business"

    @pytest.mark.asyncio
    async def test_complete_link_stores_session_type(self):
        fetcher, client = _make_fetcher()
        client.create_session = AsyncMock(
            return_value={
                "session_id": "sess-1",
                "accounts": [{"uid": "acc-1"}],
                "aspsp": {"name": "Bank", "country": "ES"},
                "access": {"valid_until": "2024-01-01T00:00:00+00:00"},
                "psu_type": "business",
            }
        )

        completion = await fetcher.complete_link(
            _external_entity(payload={"psu_type": "personal"}), {"code": "code-1"}
        )

        assert completion.payload["psu_type"] == "business"

    @pytest.mark.asyncio
    async def test_complete_link_falls_back_to_stored_type(self):
        fetcher, client = _make_fetcher()
        client.create_session = AsyncMock(
            return_value={
                "session_id": "sess-1",
                "accounts": [{"uid": "acc-1"}],
                "aspsp": {"name": "Bank", "country": "ES"},
                "access": {"valid_until": "2024-01-01T00:00:00+00:00"},
            }
        )

        completion = await fetcher.complete_link(
            _external_entity(payload={"psu_type": "business"}), {"code": "code-1"}
        )

        assert completion.payload["psu_type"] == "business"

    @pytest.mark.asyncio
    async def test_get_entities_exposes_listed_types(self):
        fetcher, client = _make_fetcher()
        client.get_aspsps = AsyncMock(
            return_value=[
                self._aspsp(psu_types=["personal", "business"]),
                {"name": "Other", "country": "ES"},
            ]
        )

        entities = await fetcher.get_entities(country="ES")

        assert entities[0].psu_types == ["personal", "business"]
        assert entities[1].psu_types is None


class TestGlobalPosition:
    @pytest.mark.asyncio
    async def test_builds_accounts_from_balances(self):
        fetcher, client = _make_fetcher()
        client.get_account_balances = AsyncMock(
            return_value={
                "balances": [
                    {
                        "balance_type": "CLAV",
                        "balance_amount": {"amount": "100.50", "currency": "EUR"},
                    }
                ]
            }
        )

        external_entity = _external_entity(
            status=ExternalEntityStatus.LINKED,
            provider_instance_id="sess-1",
            payload={
                "accounts": [
                    {
                        "uid": "acc-uid",
                        "currency": "EUR",
                        "name": "Main",
                        "iban": "ES123",
                        "cash_account_type": "SVGS",
                    }
                ]
            },
        )
        entity = Entity(
            id=uuid4(),
            name="Bank",
            natural_id="BANKESMM",
            type=EntityType.FINANCIAL_INSTITUTION,
            origin=EntityOrigin.EXTERNALLY_PROVIDED,
            icon_url=None,
        )

        position = await fetcher.global_position(
            ExternalEntityFetchRequest(external_entity=external_entity, entity=entity)
        )

        accounts = position.products[ProductType.ACCOUNT].entries
        assert len(accounts) == 1
        assert str(accounts[0].total) == "100.50"
        assert accounts[0].currency == "EUR"
        assert accounts[0].type == AccountType.SAVINGS
        assert accounts[0].iban == "ES123"

    @pytest.mark.asyncio
    async def test_builds_checking_account_when_it_is_the_only_account(self):
        fetcher, client = _make_fetcher()
        client.get_account_balances = AsyncMock(
            return_value={
                "balances": [
                    {
                        "balance_type": "CLAV",
                        "balance_amount": {"amount": "42.00", "currency": "EUR"},
                    }
                ]
            }
        )
        external_entity = _external_entity(
            status=ExternalEntityStatus.LINKED,
            provider_instance_id="sess-1",
            payload={
                "aspsp": {"name": "N26"},
                "accounts": [
                    {
                        "uid": "checking-account",
                        "currency": "EUR",
                        "name": "Main",
                        "cash_account_type": "CACC",
                    }
                ],
            },
        )
        entity = Entity(
            id=uuid4(),
            name="N26",
            natural_id="N26",
            type=EntityType.FINANCIAL_INSTITUTION,
            origin=EntityOrigin.EXTERNALLY_PROVIDED,
            icon_url=None,
        )

        position = await fetcher.global_position(
            ExternalEntityFetchRequest(external_entity=external_entity, entity=entity)
        )

        accounts = position.products[ProductType.ACCOUNT].entries
        assert len(accounts) == 1
        assert str(accounts[0].total) == "42.00"
        assert accounts[0].type == AccountType.CHECKING

    @pytest.mark.asyncio
    async def test_missing_balance_log_includes_safe_account_metadata(self, caplog):
        fetcher, client = _make_fetcher()
        client.get_account_balances = AsyncMock(return_value={"balances": []})
        external_entity = _external_entity(
            status=ExternalEntityStatus.LINKED,
            provider_instance_id="sess-1",
            payload={
                "aspsp": {"name": "N26"},
                "accounts": [
                    {
                        "uid": "private-account-uid",
                        "currency": "EUR",
                        "cash_account_type": "CACC",
                    }
                ],
            },
        )
        entity = Entity(
            id=uuid4(),
            name="N26",
            natural_id="N26",
            type=EntityType.FINANCIAL_INSTITUTION,
            origin=EntityOrigin.EXTERNALLY_PROVIDED,
            icon_url=None,
        )

        await fetcher.global_position(
            ExternalEntityFetchRequest(external_entity=external_entity, entity=entity)
        )

        assert "N26" in caplog.text
        assert "CACC" in caplog.text
        assert "balance count 0" in caplog.text
        assert "private-account-uid" not in caplog.text


class TestTransactions:
    @pytest.mark.asyncio
    async def test_paginates_and_skips_registered_refs(self):
        fetcher, client = _make_fetcher()
        client.get_account_transactions = AsyncMock(
            side_effect=[
                {
                    "transactions": [
                        {
                            "entry_reference": "A",
                            "transaction_amount": {"currency": "EUR", "amount": "10"},
                            "credit_debit_indicator": "DBIT",
                            "status": "BOOK",
                            "booking_date": "2026-09-01",
                        }
                    ],
                    "continuation_key": "next",
                },
                {
                    "transactions": [
                        {
                            "entry_reference": "B",
                            "transaction_amount": {"currency": "EUR", "amount": "5"},
                            "credit_debit_indicator": "CRDT",
                            "status": "BOOK",
                            "booking_date": "2026-09-02",
                        }
                    ],
                    "continuation_key": None,
                },
            ]
        )
        external_entity = _external_entity(
            status=ExternalEntityStatus.LINKED,
            payload={"accounts": [{"uid": "acc-uid", "iban": "ES123"}]},
        )
        entity = Entity(
            id=uuid4(),
            name="Bank",
            natural_id="BANKESMM",
            type=EntityType.FINANCIAL_INSTITUTION,
            origin=EntityOrigin.EXTERNALLY_PROVIDED,
            icon_url=None,
        )

        result = await fetcher.transactions(
            ExternalEntityTxFetchRequest(
                external_entity=external_entity,
                entity=entity,
                from_date=date(2026, 8, 1),
                registered_txs={"ES123:A"},
            )
        )

        assert [tx.ref for tx in result.account] == ["ES123:B"]
        assert result.account[0].iban == "ES123"
        assert client.get_account_transactions.await_args_list[1].args == (
            "acc-uid",
            "2026-08-01",
            "next",
        )
