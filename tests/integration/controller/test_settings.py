import pytest

SIGNUP_URL = "/api/v1/signup"
LOGOUT_URL = "/api/v1/logout"
SETTINGS_URL = "/api/v1/settings"

USERNAME = "testuser"
PASSWORD = "securePass123"


async def _signup_and_stay_logged_in(client):
    response = await client.post(
        SIGNUP_URL, json={"username": USERNAME, "password": PASSWORD}
    )
    assert response.status_code == 204


def _build_settings(
    currency="EUR",
    weight_unit="g",
    auto_refresh_mode="NO_2FA",
    edit_mode="QUICK",
    stablecoins=None,
    hide_unknown_tokens=False,
    tracked_quotes_interval="EIGHT_HOURS",
):
    return {
        "lastUpdate": "2025-01-01T00:00:00+00:00",
        "version": 8,
        "general": {
            "defaultCurrency": currency,
            "defaultCommodityWeightUnit": weight_unit,
            "editMode": edit_mode,
        },
        "data": {
            "autoRefresh": {
                "mode": auto_refresh_mode,
                "max_outdated": "TWELVE_HOURS",
                "entities": [],
            },
            "trackedQuotes": {"interval": tracked_quotes_interval},
        },
        "export": {},
        "importing": {},
        "assets": {
            "crypto": {
                "stablecoins": stablecoins or ["USDT", "USDC"],
                "hideUnknownTokens": hide_unknown_tokens,
            },
        },
    }


class TestGetSettings:
    @pytest.mark.asyncio
    async def test_returns_200_with_default_settings(self, client):
        await _signup_and_stay_logged_in(client)
        response = await client.get(SETTINGS_URL)
        assert response.status_code == 200
        body = await response.get_json()
        assert body["general"]["defaultCurrency"] == "EUR"
        assert body["general"]["editMode"] == "QUICK"
        assert body["version"] == 8
        assert "lastUpdate" in body

    @pytest.mark.asyncio
    async def test_returns_default_crypto_stablecoins(self, client):
        await _signup_and_stay_logged_in(client)
        response = await client.get(SETTINGS_URL)
        body = await response.get_json()
        stablecoins = body["assets"]["crypto"]["stablecoins"]
        assert "USDT" in stablecoins
        assert "USDC" in stablecoins
        assert "PUSD" in stablecoins

    @pytest.mark.asyncio
    async def test_returns_401_when_not_logged_in(self, client):
        response = await client.get(SETTINGS_URL)
        assert response.status_code == 401


class TestUpdateSettings:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "providers",
        [
            [{"provider": "OPENAI", "model": f"model-{index}"} for index in range(6)],
            [{"provider": "OPENAI", "model": "same"}] * 2,
            [{"provider": "OPENAI", "model": "   "}],
            [{"provider": "", "model": "valid"}],
        ],
    )
    async def test_invalid_priorities_do_not_save_any_sections(self, client, providers):
        await _signup_and_stay_logged_in(client)
        response = await client.post(
            SETTINGS_URL,
            json={
                "general": {"defaultCurrency": "USD"},
                "labeling": {"external": {"enabled": True, "providers": providers}},
            },
        )
        assert response.status_code == 400
        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["general"]["defaultCurrency"] == "EUR"
        assert body["labeling"]["external"]["providers"] == []

    @pytest.mark.asyncio
    async def test_priority_order_is_preserved(self, client):
        await _signup_and_stay_logged_in(client)
        providers = [
            {"provider": "CLAUDE_AGENT", "model": "claude", "upstreamProvider": None},
            {
                "provider": "OPENROUTER",
                "model": "router",
                "upstreamProvider": "openai/flex",
            },
            {"provider": "CHATGPT", "model": "chat", "upstreamProvider": None},
        ]
        response = await client.post(
            SETTINGS_URL,
            json={"labeling": {"external": {"enabled": True, "providers": providers}}},
        )
        assert response.status_code == 204
        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["labeling"]["external"]["providers"] == providers

    @pytest.mark.asyncio
    async def test_shared_ai_providers_are_saved_separately(self, client):
        await _signup_and_stay_logged_in(client)
        shared = [
            {"provider": "OPENAI", "model": "gpt-6-luna", "upstreamProvider": None}
        ]
        override = [
            {"provider": "OPENROUTER", "model": "x/y", "upstreamProvider": None}
        ]
        response = await client.post(
            SETTINGS_URL,
            json={
                "ai": {"providers": shared},
                "importing": {"ai": {"providers": override, "instructions": "x"}},
            },
        )
        assert response.status_code == 204
        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["ai"]["providers"] == shared
        assert body["importing"]["ai"] == {"providers": override, "instructions": "x"}
        assert body["labeling"]["external"]["providers"] == []

    @pytest.mark.asyncio
    async def test_update_and_get_reflects_changes(self, client):
        await _signup_and_stay_logged_in(client)
        new_settings = _build_settings(currency="USD")
        update_resp = await client.post(SETTINGS_URL, json=new_settings)
        assert update_resp.status_code == 204

        get_resp = await client.get(SETTINGS_URL)
        assert get_resp.status_code == 200
        body = await get_resp.get_json()
        assert body["general"]["defaultCurrency"] == "USD"

    @pytest.mark.asyncio
    async def test_update_currency_persists(self, client):
        await _signup_and_stay_logged_in(client)
        new_settings = _build_settings(currency="GBP")
        await client.post(SETTINGS_URL, json=new_settings)

        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["general"]["defaultCurrency"] == "GBP"

    @pytest.mark.asyncio
    async def test_update_edit_mode_persists(self, client):
        await _signup_and_stay_logged_in(client)
        new_settings = _build_settings(edit_mode="DRAFT")
        await client.post(SETTINGS_URL, json=new_settings)

        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["general"]["editMode"] == "DRAFT"

    @pytest.mark.asyncio
    async def test_update_auto_refresh_mode(self, client):
        await _signup_and_stay_logged_in(client)
        new_settings = _build_settings(auto_refresh_mode="OFF")
        await client.post(SETTINGS_URL, json=new_settings)

        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["data"]["autoRefresh"]["mode"] == "OFF"

    @pytest.mark.asyncio
    async def test_default_tracked_quotes_interval(self, client):
        await _signup_and_stay_logged_in(client)

        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["data"]["trackedQuotes"] == {"interval": "EIGHT_HOURS"}

    @pytest.mark.asyncio
    async def test_update_tracked_quotes_interval(self, client):
        await _signup_and_stay_logged_in(client)
        new_settings = _build_settings(
            auto_refresh_mode="OFF", tracked_quotes_interval="FIVE_MINUTES"
        )
        response = await client.post(SETTINGS_URL, json=new_settings)
        assert response.status_code == 204

        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["data"]["trackedQuotes"] == {"interval": "FIVE_MINUTES"}
        assert body["data"]["autoRefresh"]["mode"] == "OFF"

    @pytest.mark.asyncio
    async def test_unknown_tracked_quotes_interval_returns_400(self, client):
        await _signup_and_stay_logged_in(client)
        response = await client.post(
            SETTINGS_URL,
            json=_build_settings(
                auto_refresh_mode="OFF", tracked_quotes_interval="TWO_MINUTES"
            ),
        )
        assert response.status_code == 400

        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["data"]["trackedQuotes"] == {"interval": "EIGHT_HOURS"}
        assert body["data"]["autoRefresh"]["mode"] == "NO_2FA"

    @pytest.mark.asyncio
    async def test_wallet_discovery_interval_can_be_changed(self, client):
        await _signup_and_stay_logged_in(client)

        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["data"]["walletDiscovery"] == {"interval": "TWELVE_HOURS"}

        chosen = _build_settings()
        chosen["data"]["walletDiscovery"] = {"interval": "EVERY_UPDATE"}
        response = await client.post(SETTINGS_URL, json=chosen)
        assert response.status_code == 204

        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["data"]["walletDiscovery"] == {"interval": "EVERY_UPDATE"}

    @pytest.mark.asyncio
    async def test_tax_residence_country_can_be_chosen_and_cleared(self, client):
        await _signup_and_stay_logged_in(client)

        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["general"]["taxResidenceCountry"] is None

        chosen = _build_settings()
        chosen["general"]["taxResidenceCountry"] = "ES"
        assert (await client.post(SETTINGS_URL, json=chosen)).status_code == 204
        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["general"]["taxResidenceCountry"] == "ES"

        response = await client.post(SETTINGS_URL, json=_build_settings())
        assert response.status_code == 204
        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["general"]["taxResidenceCountry"] is None

    @pytest.mark.asyncio
    async def test_invalid_tax_residence_country_returns_400(self, client):
        await _signup_and_stay_logged_in(client)
        invalid = _build_settings(currency="USD")
        invalid["general"]["taxResidenceCountry"] = "Spain"
        response = await client.post(SETTINGS_URL, json=invalid)
        assert response.status_code == 400

        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["general"]["taxResidenceCountry"] is None
        assert body["general"]["defaultCurrency"] == "EUR"

    @pytest.mark.asyncio
    async def test_update_crypto_stablecoins(self, client):
        await _signup_and_stay_logged_in(client)
        new_settings = _build_settings(stablecoins=["DAI", "BUSD"])
        await client.post(SETTINGS_URL, json=new_settings)

        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["assets"]["crypto"]["stablecoins"] == ["DAI", "BUSD"]

    @pytest.mark.asyncio
    async def test_update_hide_unknown_tokens(self, client):
        await _signup_and_stay_logged_in(client)
        new_settings = _build_settings(hide_unknown_tokens=True)
        await client.post(SETTINGS_URL, json=new_settings)

        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["assets"]["crypto"]["hideUnknownTokens"] is True

    @pytest.mark.asyncio
    async def test_returns_400_on_invalid_body(self, client):
        await _signup_and_stay_logged_in(client)
        response = await client.post(SETTINGS_URL, json={"invalid": "data"})
        assert response.status_code == 400

    @pytest.mark.asyncio
    async def test_returns_401_when_not_logged_in(self, client):
        response = await client.post(SETTINGS_URL, json=_build_settings())
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_last_update_is_refreshed_on_save(self, client):
        await _signup_and_stay_logged_in(client)

        get_resp = await client.get(SETTINGS_URL)
        original = await get_resp.get_json()
        original_timestamp = original["lastUpdate"]

        new_settings = _build_settings(currency="JPY")
        await client.post(SETTINGS_URL, json=new_settings)

        get_resp = await client.get(SETTINGS_URL)
        updated = await get_resp.get_json()
        assert updated["lastUpdate"] != original_timestamp


class TestSettingsLifecycle:
    @pytest.mark.asyncio
    async def test_settings_persist_across_logout_login(self, client):
        await _signup_and_stay_logged_in(client)

        new_settings = _build_settings(currency="CHF")
        await client.post(SETTINGS_URL, json=new_settings)

        await client.post(LOGOUT_URL)
        await client.post(
            "/api/v1/login",
            json={"username": USERNAME, "password": PASSWORD},
        )

        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["general"]["defaultCurrency"] == "CHF"

    @pytest.mark.asyncio
    async def test_multiple_updates_last_write_wins(self, client):
        await _signup_and_stay_logged_in(client)

        await client.post(SETTINGS_URL, json=_build_settings(currency="USD"))
        await client.post(SETTINGS_URL, json=_build_settings(currency="GBP"))
        await client.post(SETTINGS_URL, json=_build_settings(currency="JPY"))

        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["general"]["defaultCurrency"] == "JPY"


ALL_SECTIONS = {"general", "data", "export", "importing", "assets", "labeling", "ai"}

LABELING = {
    "external": {
        "enabled": True,
        "providers": [
            {"provider": "OPENROUTER", "model": "m/x", "upstreamProvider": None}
        ],
        "autoRun": False,
        "minConfidence": 85,
        "maxPerRun": 150,
        "examples": {"enabled": True, "count": 10, "origins": ["MANUAL"]},
        "instructions": "Rent goes to housing.",
    }
}


class TestSettingsByKeys:
    @pytest.mark.asyncio
    async def test_get_without_keys_returns_all_sections(self, client):
        await _signup_and_stay_logged_in(client)

        body = await (await client.get(SETTINGS_URL)).get_json()

        assert set(body) == ALL_SECTIONS | {"lastUpdate", "version"}

    @pytest.mark.asyncio
    async def test_get_with_keys_returns_only_those_sections(self, client):
        await _signup_and_stay_logged_in(client)

        response = await client.get(
            SETTINGS_URL, query_string=[("key", "general"), ("key", "labeling")]
        )

        assert response.status_code == 200
        body = await response.get_json()
        assert set(body) == {"general", "labeling", "lastUpdate", "version"}
        assert body["general"]["defaultCurrency"] == "EUR"
        assert body["labeling"]["external"]["enabled"] is False

    @pytest.mark.asyncio
    async def test_get_with_invalid_key_returns_400(self, client):
        await _signup_and_stay_logged_in(client)

        response = await client.get(SETTINGS_URL, query_string={"key": "bogus"})

        assert response.status_code == 400
        body = await response.get_json()
        assert body["code"] == "INVALID_REQUEST"

    @pytest.mark.asyncio
    async def test_post_single_section_keeps_the_others(self, client):
        await _signup_and_stay_logged_in(client)
        await client.post(SETTINGS_URL, json=_build_settings(currency="USD"))

        response = await client.post(SETTINGS_URL, json={"labeling": LABELING})
        assert response.status_code == 204

        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["labeling"] == LABELING
        assert body["general"]["defaultCurrency"] == "USD"
        assert body["assets"]["crypto"]["stablecoins"] == ["USDT", "USDC"]

    @pytest.mark.asyncio
    async def test_post_without_labeling_does_not_reset_it(self, client):
        await _signup_and_stay_logged_in(client)
        await client.post(SETTINGS_URL, json={"labeling": LABELING})

        await client.post(SETTINGS_URL, json=_build_settings(currency="GBP"))

        response = await client.get(SETTINGS_URL, query_string={"key": "labeling"})
        body = await response.get_json()
        assert body["labeling"] == LABELING

    @pytest.mark.asyncio
    async def test_post_section_reflects_in_partial_get(self, client):
        await _signup_and_stay_logged_in(client)

        await client.post(
            SETTINGS_URL,
            json={"general": {"defaultCurrency": "CHF", "editMode": "DRAFT"}},
        )

        response = await client.get(SETTINGS_URL, query_string={"key": "general"})
        body = await response.get_json()
        assert body["general"] == {
            "defaultCurrency": "CHF",
            "defaultCommodityWeightUnit": "GRAM",
            "editMode": "DRAFT",
            "taxResidenceCountry": None,
        }

    @pytest.mark.asyncio
    async def test_post_unknown_section_returns_400(self, client):
        await _signup_and_stay_logged_in(client)

        response = await client.post(
            SETTINGS_URL, json={"general": {"defaultCurrency": "USD"}, "bogus": {}}
        )

        assert response.status_code == 400
        body = await response.get_json()
        assert body["code"] == "INVALID_SETTINGS"
        assert "bogus" in body["message"]

    @pytest.mark.asyncio
    async def test_post_without_sections_returns_400(self, client):
        await _signup_and_stay_logged_in(client)

        response = await client.post(
            SETTINGS_URL, json={"lastUpdate": "2025-01-01T00:00:00+00:00"}
        )

        assert response.status_code == 400

    @pytest.mark.asyncio
    async def test_post_invalid_section_does_not_save_anything(self, client):
        await _signup_and_stay_logged_in(client)

        response = await client.post(
            SETTINGS_URL,
            json={
                "general": {"defaultCurrency": "USD"},
                "data": {"autoRefresh": {"mode": "BOGUS"}},
            },
        )

        assert response.status_code == 400
        body = await (await client.get(SETTINGS_URL)).get_json()
        assert body["general"]["defaultCurrency"] == "EUR"

    @pytest.mark.asyncio
    async def test_post_non_object_body_returns_400(self, client):
        await _signup_and_stay_logged_in(client)

        response = await client.post(SETTINGS_URL, json=["general"])

        assert response.status_code == 400
