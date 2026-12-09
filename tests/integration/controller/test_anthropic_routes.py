import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
import pytest_asyncio
from application.use_cases.connect_external_integration import (
    ConnectExternalIntegrationImpl,
)
from application.use_cases.disconnect_external_integration import (
    DisconnectExternalIntegrationImpl,
)
from application.use_cases.get_ai_models import GetAIModelsImpl
from application.use_cases.get_external_integrations import (
    GetExternalIntegrationsImpl,
)
from application.use_cases.validate_ai_model import ValidateAIModelImpl
from domain.ai import (
    AIGenerationRequest,
    AIGenerationStatus,
    AIJsonSchema,
    AIMessage,
    AIMessageRole,
)
from domain.data_init import DatasourceInitContext
from domain.external_integration import ExternalIntegrationId
from infrastructure.client.ai.anthropic.anthropic_client import AnthropicClient
from infrastructure.client.http.http_response import HttpResponse
from infrastructure.controller.config import quart
from infrastructure.controller.exception_handler import register_exception_handlers
from infrastructure.controller.routes.connect_external_integration import (
    connect_external_integration,
)
from infrastructure.controller.routes.disconnect_external_integration import (
    disconnect_external_integration,
)
from infrastructure.controller.routes.get_ai_models import get_ai_models
from infrastructure.controller.routes.get_external_integrations import (
    get_external_integrations,
)
from infrastructure.controller.routes.validate_ai_model import validate_ai_model
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.upgrader import DatabaseUpgrader
from infrastructure.repository.db.version_registry import versions
from infrastructure.repository.external_integration.external_integration_repository import (
    ExternalIntegrationRepository,
)

ANTHROPIC = ExternalIntegrationId.ANTHROPIC
WORKSPACE_KEY = "sk-ant-api03-workspace"
ORGANIZATION_KEY = "sk-ant-api03-organization"
WORKSPACE_ID = "wrkspc_01Finanze"
MODELS = [
    {
        "type": "model",
        "id": "claude-sonnet-5-5",
        "display_name": "Claude Sonnet 5.5",
        "lifecycle": "active",
        "max_input_tokens": 1_000_000,
        "max_tokens": 128_000,
        "capabilities": {
            "effort": {
                "supported": True,
                "low": {"supported": True},
                "medium": {"supported": True},
                "high": {"supported": True},
                "xhigh": {"supported": True},
                "max": {"supported": True},
            },
            "image_input": {"supported": True},
            "pdf_input": {"supported": True},
            "structured_outputs": {"supported": True},
        },
    },
    {
        "type": "model",
        "id": "claude-no-json",
        "display_name": "No JSON",
        "lifecycle": "deprecated",
        "max_input_tokens": 200_000,
        "max_tokens": 8_192,
        "capabilities": {
            "effort": {"supported": False},
            "image_input": {"supported": False},
            "pdf_input": {"supported": False},
            "structured_outputs": {"supported": False},
        },
    },
]


def _error(status: int, error_type: str, message: str) -> HttpResponse:
    return HttpResponse(
        httpx.Response(
            status,
            json={"type": "error", "error": {"type": error_type, "message": message}},
        )
    )


class FakeAnthropicAPI:
    def __init__(self):
        self.messages: list[dict] = []

    async def request(self, method, url, headers=None, **kwargs):
        headers = headers or {}
        assert headers["anthropic-version"] == "2026-10-21"
        assert "authorization" not in {key.lower() for key in headers}
        key = headers.get("x-api-key")
        if key not in (WORKSPACE_KEY, ORGANIZATION_KEY):
            return _error(401, "authentication_error", "invalid x-api-key")
        workspace = headers.get("anthropic-workspace-id")
        if key == ORGANIZATION_KEY and workspace is None:
            return _error(
                400,
                "invalid_request_error",
                "This API key is not scoped to a workspace, so this request must include the anthropic-workspace-id header with the ID of the workspace to use.",
            )
        if workspace is not None and workspace != WORKSPACE_ID:
            return _error(404, "not_found_error", "Workspace `1234` not found.")

        path = url.removeprefix("https://api.anthropic.com/v1")
        if method == "GET" and path == "/models":
            limit = kwargs["params"]["limit"]
            return HttpResponse(
                httpx.Response(
                    200,
                    json={
                        "data": MODELS[:limit],
                        "has_more": limit < len(MODELS),
                        "first_id": MODELS[0]["id"],
                        "last_id": MODELS[: min(limit, len(MODELS))][-1]["id"],
                    },
                )
            )
        if method == "GET" and path.startswith("/models/"):
            model_id = path.removeprefix("/models/")
            model = next((m for m in MODELS if m["id"] == model_id), None)
            if model is None:
                return _error(404, "not_found_error", f"model: {model_id}")
            return HttpResponse(httpx.Response(200, json=model))
        if method == "POST" and path == "/messages":
            self.messages.append(kwargs["json"])
            return HttpResponse(httpx.Response(200, text=_stream('{"rows": []}')))
        return _error(404, "not_found_error", "Not found")


def _stream(text: str) -> str:
    events = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 20}}},
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "text", "text": ""},
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "text_delta", "text": text},
        },
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn"},
            "usage": {"output_tokens": 5},
        },
        {"type": "message_stop"},
    ]
    return "".join(
        f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events
    )


@pytest_asyncio.fixture
async def ctx(tmp_path):
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    client = DBClient(connection)
    await DatabaseUpgrader(
        client, versions, DatasourceInitContext(config=AsyncMock())
    ).upgrade()
    repository = ExternalIntegrationRepository(client)

    api = FakeAnthropicAPI()
    anthropic = AnthropicClient()
    anthropic.BACKOFF_SECONDS = 0
    anthropic._session = AsyncMock()
    anthropic._session.request.side_effect = api.request
    integrations = {ANTHROPIC: anthropic}
    get_uc = GetExternalIntegrationsImpl(repository, integrations)
    connect_uc = ConnectExternalIntegrationImpl(repository, integrations)
    disconnect_uc = DisconnectExternalIntegrationImpl(repository, integrations)
    models_uc = GetAIModelsImpl(repository, integrations)
    validate_uc = ValidateAIModelImpl(repository, integrations)

    static_dir = tmp_path / "static"
    static_dir.mkdir()
    app = quart(static_dir)
    register_exception_handlers(app)

    @app.route("/api/v1/integrations", methods=["GET"])
    async def get_integrations_route():
        return await get_external_integrations(get_uc)

    @app.route("/api/v1/integrations/<integration_id>", methods=["POST"])
    async def connect_route(integration_id: str):
        return await connect_external_integration(connect_uc, integration_id)

    @app.route("/api/v1/integrations/<integration_id>", methods=["DELETE"])
    async def disconnect_route(integration_id: str):
        return await disconnect_external_integration(disconnect_uc, integration_id)

    @app.route("/api/v1/ai/providers/<provider_id>/models", methods=["GET"])
    async def models_route(provider_id: str):
        return await get_ai_models(models_uc, provider_id)

    @app.route("/api/v1/ai/models/validate", methods=["POST"])
    async def validate_route():
        return await validate_ai_model(validate_uc)

    yield SimpleNamespace(
        http=app.test_client(),
        repository=repository,
        anthropic=anthropic,
        api=api,
    )

    connection.close()


async def _integration(ctx) -> dict:
    response = await ctx.http.get("/api/v1/integrations")
    integrations = (await response.get_json())["integrations"]
    return next(i for i in integrations if i["id"] == ANTHROPIC.value)


async def _connect(ctx, payload: dict):
    return await ctx.http.post(
        f"/api/v1/integrations/{ANTHROPIC.value}", json={"payload": payload}
    )


@pytest.mark.asyncio
async def test_connects_lists_models_validates_and_generates(ctx):
    integration = await _integration(ctx)
    assert (integration["name"], integration["type"], integration["status"]) == (
        "Anthropic",
        "AI_PROVIDER",
        "OFF",
    )
    assert integration["available"] is True
    assert integration["family"] == {"id": "ANTHROPIC", "name": "Anthropic"}
    assert integration["platforms"] == ["DESKTOP", "SELF_HOSTED", "MOBILE"]
    assert integration["payload_schema"] == {
        "api_key": "API Key",
        "workspace_id": "Workspace ID",
    }
    assert integration["optional_fields"] == ["workspace_id"]

    response = await _connect(ctx, {"api_key": WORKSPACE_KEY, "workspace_id": " "})

    assert response.status_code == 204
    assert (await _integration(ctx))["status"] == "ON"
    credentials = await ctx.repository.get_payload(ANTHROPIC)
    assert credentials == {"api_key": WORKSPACE_KEY}

    models = await ctx.http.get(
        f"/api/v1/ai/providers/{ANTHROPIC.value}/models?task=IMPORTING"
    )
    assert models.status_code == 200
    assert [
        (model["id"], model["name"], model["eligible"], model["input_modalities"])
        for model in (await models.get_json())["models"]
    ] == [
        (
            "claude-sonnet-5-5",
            "Claude Sonnet 5.5",
            True,
            ["DOCUMENT", "IMAGE", "TEXT"],
        ),
        ("claude-no-json", "No JSON", False, ["TEXT"]),
    ]

    valid = await ctx.http.post(
        "/api/v1/ai/models/validate",
        json={
            "provider": "ANTHROPIC",
            "model": "claude-sonnet-5-5",
            "task": "LABELING",
        },
    )
    assert (await valid.get_json())["valid"] is True
    missing = await ctx.http.post(
        "/api/v1/ai/models/validate",
        json={"provider": "ANTHROPIC", "model": "claude-missing", "task": "LABELING"},
    )
    assert (await missing.get_json())["valid"] is False

    generation = await ctx.anthropic.generate(
        AIGenerationRequest(
            model="claude-sonnet-5-5",
            messages=[AIMessage(role=AIMessageRole.USER, content="Extract")],
            instructions="Extract rows",
            response_schema=AIJsonSchema(name="rows", schema={"type": "object"}),
        ),
        credentials,
    )
    assert generation.status == AIGenerationStatus.COMPLETED
    assert generation.text == '{"rows": []}'
    assert ctx.api.messages[-1]["output_config"] == {
        "format": {"type": "json_schema", "schema": {"type": "object"}}
    }

    response = await ctx.http.delete(f"/api/v1/integrations/{ANTHROPIC.value}")
    assert response.status_code == 204
    assert (await _integration(ctx))["status"] == "OFF"
    assert await ctx.repository.get_payload(ANTHROPIC) is None


@pytest.mark.asyncio
async def test_organization_key_needs_a_workspace(ctx):
    response = await _connect(ctx, {"api_key": ORGANIZATION_KEY})

    assert response.status_code == 400
    assert (await response.get_json())["code"] == "WORKSPACE_REQUIRED"
    assert (await _integration(ctx))["status"] == "OFF"

    response = await _connect(
        ctx, {"api_key": ORGANIZATION_KEY, "workspace_id": "wrkspc_other"}
    )
    assert response.status_code == 401
    assert (await response.get_json())["code"] == "INVALID_CREDENTIALS"

    response = await _connect(
        ctx, {"api_key": ORGANIZATION_KEY, "workspace_id": WORKSPACE_ID}
    )
    assert response.status_code == 204
    credentials = await ctx.repository.get_payload(ANTHROPIC)
    assert credentials == {"api_key": ORGANIZATION_KEY, "workspace_id": WORKSPACE_ID}

    models = await ctx.http.get(f"/api/v1/ai/providers/{ANTHROPIC.value}/models")
    assert models.status_code == 200
    assert len((await models.get_json())["models"]) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [{"api_key": "sk-ant-api03-wrong"}, {"api_key": "sk-ant-admin01-key"}, {}],
)
async def test_invalid_keys_are_rejected(ctx, payload):
    response = await _connect(ctx, payload)

    assert response.status_code == 401
    assert (await response.get_json())["code"] == "INVALID_CREDENTIALS"
    assert (await _integration(ctx))["status"] == "OFF"


@pytest.mark.asyncio
async def test_models_require_a_connection(ctx):
    response = await ctx.http.get(f"/api/v1/ai/providers/{ANTHROPIC.value}/models")

    assert response.status_code == 409
    assert (await response.get_json())["code"] == "REQUIRED_INTEGRATION"
