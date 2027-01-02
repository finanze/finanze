import json
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from domain.ai import (
    AIAttachment,
    AIClientFeature,
    AIGenerationRequest,
    AIGenerationStatus,
    AIInputModality,
    AIJsonSchema,
    AIMessage,
    AIMessageRole,
    AIModelCapability,
    AIReasoningEffort,
)
from domain.dezimal import Dezimal
from domain.entity import Feature
from domain.exception.exceptions import (
    AIProviderError,
    AIProviderErrorCode,
    IntegrationSetupError,
    IntegrationSetupErrorCode,
    TooManyRequests,
)
from domain.template_fields import TEMPLATE_FIELD_MATRIX
from domain.template_type import TemplateType
from infrastructure.ai_import.import_schema import (
    build_schema,
    import_schema_fields,
    signed_amounts,
)
from infrastructure.client.ai.anthropic.anthropic_client import (
    API_VERSION,
    DEFAULT_MAX_TOKENS,
    MODEL_TTL_SECONDS,
    AnthropicClient,
)
from infrastructure.client.http.http_response import HttpResponse

MODEL = "claude-opus-5-5"
CREDENTIALS = {"api_key": "sk-ant-api03-key"}
ALL_EFFORTS = ("low", "medium", "high", "xhigh", "max")
SCHEMA = AIJsonSchema(
    name="rows",
    schema={
        "type": "object",
        "properties": {"rows": {"type": "array", "items": {"type": "string"}}},
        "required": ["rows"],
        "additionalProperties": False,
    },
)
WORKSPACE_REQUIRED_ERROR = {
    "type": "error",
    "error": {
        "type": "invalid_request_error",
        "message": "This API key is not scoped to a workspace, so this request must include the anthropic-workspace-id header with the ID of the workspace to use.",
    },
}


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _error(status_type: str, message: str = "", code: str | None = None) -> dict:
    error = {"type": status_type, "message": message}
    if code:
        error["details"] = {"error_code": code}
    return {"type": "error", "error": error, "request_id": "req_1"}


def _response(status: int, body=None, headers=None, text=None) -> HttpResponse:
    if text is not None:
        return HttpResponse(httpx.Response(status, text=text, headers=headers))
    return HttpResponse(httpx.Response(status, json=body or {}, headers=headers))


def _client(*responses, clock=None) -> AnthropicClient:
    client = AnthropicClient(clock=clock or Clock())
    client.BACKOFF_SECONDS = 0
    client._session = AsyncMock()
    client._session.request.side_effect = list(responses)
    return client


def _sent(client: AnthropicClient, index: int = 0):
    call = client._session.request.call_args_list[index]
    return call.args[0], call.args[1], call.kwargs


def _model(
    model_id: str = MODEL,
    *,
    efforts=ALL_EFFORTS,
    image: bool = True,
    pdf: bool = True,
    structured: bool = True,
    max_tokens: int | None = 128_000,
    max_input_tokens: int | None = 1_000_000,
    lifecycle: str = "active",
    with_capabilities: bool = True,
    web_search: bool = False,
) -> dict:
    capabilities = None
    if with_capabilities:
        capabilities = {
            "batch": {"supported": True},
            "effort": {
                "supported": bool(efforts),
                **{level: {"supported": level in efforts} for level in ALL_EFFORTS},
            },
            "image_input": {"supported": image},
            "pdf_input": {"supported": pdf},
            "server_tools": {"web_search": {"supported": web_search}},
            "structured_outputs": {"supported": structured},
            "thinking": {"supported": True, "types": {"adaptive": {"supported": True}}},
        }
    return {
        "type": "model",
        "id": model_id,
        "display_name": f"Name of {model_id}",
        "capabilities": capabilities,
        "lifecycle": lifecycle,
        "max_input_tokens": max_input_tokens,
        "max_tokens": max_tokens,
    }


def _models_page(*models: dict, has_more: bool = False) -> dict:
    return {
        "data": list(models),
        "has_more": has_more,
        "first_id": models[0]["id"] if models else None,
        "last_id": models[-1]["id"] if models else None,
    }


def _sse(*events: dict) -> str:
    return "".join(
        f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events
    )


def _stream(
    *texts: str,
    stop_reason: str = "end_turn",
    stop_details: dict | None = None,
    finished: bool = True,
) -> HttpResponse:
    events = [
        {
            "type": "message_start",
            "message": {
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "content": [],
                "model": MODEL,
                "stop_reason": None,
                "usage": {
                    "input_tokens": 10,
                    "cache_creation_input_tokens": 2,
                    "cache_read_input_tokens": 5,
                    "output_tokens": 1,
                },
            },
        },
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "thinking", "thinking": "", "signature": ""},
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "thinking_delta", "thinking": "hidden"},
        },
        {"type": "content_block_stop", "index": 0},
        {"type": "ping"},
    ]
    for index, text in enumerate(texts, start=1):
        events += [
            {
                "type": "content_block_start",
                "index": index,
                "content_block": {"type": "text", "text": ""},
            },
            *[
                {
                    "type": "content_block_delta",
                    "index": index,
                    "delta": {"type": "text_delta", "text": chunk},
                }
                for chunk in (text[: len(text) // 2], text[len(text) // 2 :])
            ],
            {"type": "content_block_stop", "index": index},
        ]
    if finished:
        events += [
            {
                "type": "message_delta",
                "delta": {
                    "stop_reason": stop_reason,
                    "stop_sequence": None,
                    "stop_details": stop_details,
                },
                "usage": {"output_tokens": 42},
            },
            {"type": "message_stop"},
        ]
    return _response(
        200, text=_sse(*events), headers={"content-type": "text/event-stream"}
    )


def _request(**kwargs) -> AIGenerationRequest:
    kwargs.setdefault("messages", [AIMessage(role=AIMessageRole.USER, content="hello")])
    return AIGenerationRequest(model=MODEL, **kwargs)


def _generation_client(*responses, model: dict | None = None) -> AnthropicClient:
    return _client(_response(200, model or _model()), *responses)


class TestAnthropicClientFeatures:
    def test_lists_models_without_custom_models_or_decisions(self):
        assert AnthropicClient().features() == {
            AIClientFeature.GENERATION,
            AIClientFeature.MODEL_LISTING,
            AIClientFeature.ATTACHMENTS,
        }


class TestAnthropicClientSetup:
    @pytest.mark.asyncio
    async def test_validates_key_with_api_key_header(self):
        client = _client(_response(200, _models_page(_model())))
        await client.setup({"api_key": "  sk-ant-api03-key \n"})

        method, url, kwargs = _sent(client)
        assert method == "GET"
        assert url == "https://api.anthropic.com/v1/models"
        assert kwargs["params"] == {"limit": 1}
        assert kwargs["headers"] == {
            "anthropic-version": API_VERSION,
            "x-api-key": "sk-ant-api03-key",
        }

    @pytest.mark.asyncio
    async def test_sends_workspace_header_when_given(self):
        client = _client(_response(200, _models_page()))
        await client.setup({**CREDENTIALS, "workspace_id": " wrkspc_01Abc "})

        assert _sent(client)[2]["headers"]["anthropic-workspace-id"] == "wrkspc_01Abc"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "payload",
        [
            {"api_key": ""},
            {"api_key": "   "},
            {"api_key": "sk-ant-api03 key"},
            {"api_key": "sk-ant-api03-ké"},
            {"api_key": "sk-ant-admin01-key"},
            {**CREDENTIALS, "workspace_id": "wrkspc 1"},
        ],
    )
    async def test_rejects_malformed_keys_without_calling_the_api(self, payload):
        client = _client()
        with pytest.raises(IntegrationSetupError) as error:
            await client.setup(payload)
        assert error.value.code == IntegrationSetupErrorCode.INVALID_CREDENTIALS
        client._session.request.assert_not_called()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "status,body,payload,expected",
        [
            (
                401,
                _error("authentication_error", "invalid x-api-key"),
                CREDENTIALS,
                IntegrationSetupErrorCode.INVALID_CREDENTIALS,
            ),
            (
                400,
                WORKSPACE_REQUIRED_ERROR,
                CREDENTIALS,
                IntegrationSetupErrorCode.WORKSPACE_REQUIRED,
            ),
            (
                400,
                _error(
                    "invalid_request_error",
                    "anthropic-workspace-id header must be a valid workspace ID.",
                ),
                {**CREDENTIALS, "workspace_id": "nope"},
                IntegrationSetupErrorCode.INVALID_CREDENTIALS,
            ),
            (
                404,
                _error("not_found_error", "Workspace `1234` not found."),
                {**CREDENTIALS, "workspace_id": "wrkspc_other"},
                IntegrationSetupErrorCode.INVALID_CREDENTIALS,
            ),
            (
                403,
                _error("permission_error", "no permission for this endpoint"),
                CREDENTIALS,
                IntegrationSetupErrorCode.NOT_ENTITLED,
            ),
            (
                400,
                _error("invalid_request_error", "on hold", "organization_on_hold"),
                CREDENTIALS,
                IntegrationSetupErrorCode.NOT_ENTITLED,
            ),
            (
                402,
                _error("billing_error", "Billing error"),
                CREDENTIALS,
                IntegrationSetupErrorCode.NOT_ENTITLED,
            ),
            (
                400,
                _error("invalid_request_error", "Something unexpected"),
                CREDENTIALS,
                IntegrationSetupErrorCode.UNKNOWN,
            ),
        ],
    )
    async def test_maps_rejections(self, status, body, payload, expected):
        client = _client(_response(status, body))
        with pytest.raises(IntegrationSetupError) as error:
            await client.setup(payload)
        assert error.value.code == expected
        assert client._session.request.call_count == 1

    @pytest.mark.asyncio
    async def test_overloaded_api_is_unreachable_after_retries(self):
        overloaded = _response(529, _error("overloaded_error", "Overloaded"))
        client = _client(*[overloaded] * (AnthropicClient.MAX_RETRIES + 1))
        with pytest.raises(IntegrationSetupError) as error:
            await client.setup(CREDENTIALS)
        assert error.value.code == IntegrationSetupErrorCode.UNREACHABLE
        assert client._session.request.call_count == AnthropicClient.MAX_RETRIES + 1

    @pytest.mark.asyncio
    async def test_network_failure_is_unreachable(self):
        client = _client(httpx.ConnectError("offline"))
        with pytest.raises(IntegrationSetupError) as error:
            await client.setup(CREDENTIALS)
        assert error.value.code == IntegrationSetupErrorCode.UNREACHABLE

    @pytest.mark.asyncio
    async def test_rate_limit_raises_too_many_requests(self):
        limited = _response(429, _error("rate_limit_error", "Rate limited"))
        client = _client(*[limited] * (AnthropicClient.MAX_RETRIES + 1))
        with pytest.raises(TooManyRequests):
            await client.setup(CREDENTIALS)


class TestAnthropicClientModels:
    @pytest.mark.asyncio
    async def test_lists_models_with_their_capabilities(self):
        client = _client(
            _response(
                200,
                _models_page(
                    _model(),
                    _model("claude-haiku-4-5", efforts=(), pdf=False),
                    _model("claude-legacy", with_capabilities=False),
                    _model("claude-retired", lifecycle="retired"),
                ),
            )
        )
        models = await client.list_models(CREDENTIALS)

        assert [model.id for model in models] == [
            MODEL,
            "claude-haiku-4-5",
            "claude-legacy",
        ]
        opus, haiku, legacy = models
        assert opus.name == f"Name of {MODEL}"
        assert opus.capabilities == {
            AIModelCapability.STRUCTURED_OUTPUT,
            AIModelCapability.REASONING,
        }
        assert opus.input_modalities == {
            AIInputModality.TEXT,
            AIInputModality.IMAGE,
            AIInputModality.DOCUMENT,
        }
        assert opus.context_length == 1_000_000
        assert haiku.capabilities == {AIModelCapability.STRUCTURED_OUTPUT}
        assert haiku.input_modalities == {AIInputModality.TEXT, AIInputModality.IMAGE}
        assert legacy.capabilities == {AIModelCapability.STRUCTURED_OUTPUT}
        assert legacy.input_modalities is None
        assert _sent(client)[2]["params"] == {"limit": 1000}

    @pytest.mark.asyncio
    async def test_model_without_structured_outputs_has_no_task_capability(self):
        client = _client(_response(200, _model(structured=False, efforts=())))
        model = await client.get_model(MODEL, CREDENTIALS)
        assert model.capabilities == set()

    @pytest.mark.asyncio
    async def test_follows_pagination(self):
        client = _client(
            _response(200, _models_page(_model("a"), has_more=True)),
            _response(200, _models_page(_model("b"))),
        )
        models = await client.list_models(CREDENTIALS)

        assert [model.id for model in models] == ["a", "b"]
        assert _sent(client, 1)[2]["params"] == {"limit": 1000, "after_id": "a"}

    @pytest.mark.asyncio
    async def test_listing_fills_the_model_cache(self):
        client = _client(_response(200, _models_page(_model())))
        await client.list_models(CREDENTIALS)

        model = await client.get_model(MODEL, CREDENTIALS)

        assert model.id == MODEL
        assert client._session.request.call_count == 1

    @pytest.mark.asyncio
    async def test_get_model_quotes_the_id_and_caches_it(self):
        clock = Clock()
        client = _client(
            _response(200, _model("claude/odd id")),
            _response(200, _model("claude/odd id")),
            clock=clock,
        )
        await client.get_model("claude/odd id", CREDENTIALS)
        await client.get_model("claude/odd id", CREDENTIALS)
        assert client._session.request.call_count == 1
        assert _sent(client)[1].endswith("/models/claude%2Fodd%20id")

        clock.now += MODEL_TTL_SECONDS
        await client.get_model("claude/odd id", CREDENTIALS)
        assert client._session.request.call_count == 2

    @pytest.mark.asyncio
    async def test_cache_is_per_key(self):
        client = _client(_response(200, _model()), _response(200, _model()))
        await client.get_model(MODEL, CREDENTIALS)
        await client.get_model(MODEL, {"api_key": "sk-ant-api03-other"})
        assert client._session.request.call_count == 2

    @pytest.mark.asyncio
    async def test_unknown_model_is_none(self):
        client = _client(_response(404, _error("not_found_error", f"model: {MODEL}")))
        assert await client.get_model(MODEL, CREDENTIALS) is None

    @pytest.mark.asyncio
    async def test_retired_model_is_none(self):
        client = _client(_response(200, _model(lifecycle="retired")))
        assert await client.get_model(MODEL, CREDENTIALS) is None

    @pytest.mark.asyncio
    async def test_missing_workspace_is_invalid_credentials(self):
        client = _client(
            _response(404, _error("not_found_error", "Workspace `1234` not found."))
        )
        with pytest.raises(AIProviderError) as error:
            await client.get_model(MODEL, CREDENTIALS)
        assert error.value.code == AIProviderErrorCode.INVALID_CREDENTIALS

    @pytest.mark.asyncio
    @pytest.mark.parametrize("credentials", [None, {}, {"api_key": " "}])
    async def test_requires_a_key(self, credentials):
        client = _client()
        with pytest.raises(AIProviderError) as error:
            await client.list_models(credentials)
        assert error.value.code == AIProviderErrorCode.INVALID_CREDENTIALS
        client._session.request.assert_not_called()

    @pytest.mark.asyncio
    async def test_unexpected_listing_body_is_unavailable(self):
        client = _client(_response(200, text="<html>proxy</html>"))
        with pytest.raises(AIProviderError) as error:
            await client.list_models(CREDENTIALS)
        assert error.value.code == AIProviderErrorCode.UNAVAILABLE

    @pytest.mark.asyncio
    async def test_teardown_clears_the_cache(self):
        client = _client(_response(200, _model()), _response(200, _model()))
        await client.get_model(MODEL, CREDENTIALS)
        await client.teardown(CREDENTIALS)
        await client.get_model(MODEL, CREDENTIALS)
        assert client._session.request.call_count == 2


class TestAnthropicClientGenerate:
    @pytest.mark.asyncio
    async def test_streams_a_structured_generation(self):
        client = _generation_client(_stream('{"rows": ', '["a"]}'))
        generation = await client.generate(
            _request(
                instructions="Extract rows",
                response_schema=SCHEMA,
                temperature=Dezimal(0),
            ),
            CREDENTIALS,
        )

        assert generation.status == AIGenerationStatus.COMPLETED
        assert generation.text == '{"rows": ["a"]}'
        assert generation.usage.input_tokens == 17
        assert generation.usage.output_tokens == 42

        method, url, kwargs = _sent(client, 1)
        assert method == "POST"
        assert url == "https://api.anthropic.com/v1/messages"
        assert kwargs["headers"]["x-api-key"] == CREDENTIALS["api_key"]
        assert kwargs["json"] == {
            "model": MODEL,
            "max_tokens": DEFAULT_MAX_TOKENS,
            "messages": [{"role": "user", "content": "hello"}],
            "stream": True,
            "system": "Extract rows",
            "output_config": {
                "format": {"type": "json_schema", "schema": SCHEMA.schema}
            },
        }

    @pytest.mark.asyncio
    async def test_searches_the_web_and_keeps_only_the_answer(self):
        searched = [
            {
                "type": "content_block_start",
                "index": 2,
                "content_block": {"type": "server_tool_use", "name": "web_search"},
            },
            {
                "type": "content_block_start",
                "index": 3,
                "content_block": {"type": "web_search_tool_result", "content": []},
            },
        ]
        said, answered = (
            await _stream("I will look it up {").text(),
            await _stream('{"ok": true}').text(),
        )
        start = said.index("event: message_delta")
        stream = (
            said[:start]
            + _sse(*searched)
            + answered.replace('"index": 1', '"index": 4')
        )
        client = _generation_client(
            _response(200, text=stream), model=_model(web_search=True)
        )

        result = await client.generate(_request(web_searches=5), CREDENTIALS)

        assert _sent(client, 1)[2]["json"]["tools"] == [
            {"type": "web_search_20250305", "name": "web_search", "max_uses": 5}
        ]
        assert result.text == '{"ok": true}'

    @pytest.mark.parametrize("supported", [True, False])
    @pytest.mark.asyncio
    async def test_the_model_tells_whether_it_searches(self, supported):
        client = _client(_response(200, _model(web_search=supported)))
        model = await client.get_model(MODEL, CREDENTIALS)
        assert (AIModelCapability.WEB_SEARCH in model.capabilities) is supported

    @pytest.mark.asyncio
    async def test_max_tokens_never_exceeds_the_model_limit(self):
        client = _generation_client(_stream("{}"), model=_model(max_tokens=8_000))
        await client.generate(_request(max_output_tokens=16_000), CREDENTIALS)
        assert _sent(client, 1)[2]["json"]["max_tokens"] == 8_000

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "requested,supported,expected",
        [
            (AIReasoningEffort.NONE, ALL_EFFORTS, "low"),
            (AIReasoningEffort.EXTRA_HIGH, ALL_EFFORTS, "xhigh"),
            (AIReasoningEffort.EXTRA_HIGH, ("low", "medium", "high"), "low"),
            (AIReasoningEffort.HIGH, (), None),
            (None, ALL_EFFORTS, None),
        ],
    )
    async def test_sends_effort_only_when_requested_and_supported(
        self, requested, supported, expected
    ):
        client = _generation_client(_stream("{}"), model=_model(efforts=supported))
        await client.generate(_request(reasoning_effort=requested), CREDENTIALS)

        body = _sent(client, 1)[2]["json"]
        assert body.get("output_config", {}).get("effort") == expected
        assert "thinking" not in body
        assert "temperature" not in body

    @pytest.mark.asyncio
    async def test_sends_attachments_before_the_text(self):
        client = _generation_client(_stream("{}"))
        message = AIMessage(
            role=AIMessageRole.USER,
            content="Extract",
            attachments=[
                AIAttachment(mime_type="image/png", data=b"png"),
                AIAttachment(mime_type="application/pdf", data=b"pdf", name="a.pdf"),
            ],
        )
        await client.generate(_request(messages=[message]), CREDENTIALS)

        assert _sent(client, 1)[2]["json"]["messages"][0]["content"] == [
            {
                "type": "image",
                "source": {"type": "base64", "media_type": "image/png", "data": "cG5n"},
            },
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": "cGRm",
                },
            },
            {"type": "text", "text": "Extract"},
        ]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "attachment,model",
        [
            (AIAttachment(mime_type="image/heic", data=b"x"), _model()),
            (AIAttachment(mime_type="text/csv", data=b"x"), _model()),
            (AIAttachment(mime_type="image/png", data=b"x"), _model(image=False)),
            (AIAttachment(mime_type="application/pdf", data=b"x"), _model(pdf=False)),
        ],
    )
    async def test_rejects_attachments_the_model_cannot_read(self, attachment, model):
        client = _generation_client(model=model)
        message = AIMessage(
            role=AIMessageRole.USER, content="x", attachments=[attachment]
        )
        with pytest.raises(AIProviderError) as error:
            await client.generate(_request(messages=[message]), CREDENTIALS)
        assert error.value.code == AIProviderErrorCode.UNSUPPORTED_OPERATION
        assert client._session.request.call_count == 1

    @pytest.mark.asyncio
    async def test_schema_needs_structured_outputs(self):
        client = _generation_client(model=_model(structured=False))
        with pytest.raises(AIProviderError) as error:
            await client.generate(_request(response_schema=SCHEMA), CREDENTIALS)
        assert error.value.code == AIProviderErrorCode.UNSUPPORTED_OPERATION

    @pytest.mark.asyncio
    async def test_rejects_upstream_providers(self):
        client = _client()
        with pytest.raises(AIProviderError) as error:
            await client.generate(_request(upstream_provider="x"), CREDENTIALS)
        assert error.value.code == AIProviderErrorCode.UNSUPPORTED_OPERATION
        client._session.request.assert_not_called()

    @pytest.mark.asyncio
    async def test_unknown_model_is_not_generated(self):
        client = _client(_response(404, _error("not_found_error", f"model: {MODEL}")))
        with pytest.raises(AIProviderError) as error:
            await client.generate(_request(), CREDENTIALS)
        assert error.value.code == AIProviderErrorCode.MODEL_NOT_FOUND
        assert client._session.request.call_count == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "stop_reason", ["max_tokens", "model_context_window_exceeded", "pause_turn"]
    )
    async def test_truncated_output_is_incomplete(self, stop_reason):
        client = _generation_client(_stream('{"rows": [', stop_reason=stop_reason))
        generation = await client.generate(_request(), CREDENTIALS)
        assert generation.status == AIGenerationStatus.INCOMPLETE
        assert generation.text == '{"rows": ['

    @pytest.mark.asyncio
    async def test_refusal(self):
        client = _generation_client(
            _stream(
                "",
                stop_reason="refusal",
                stop_details={
                    "type": "refusal",
                    "category": "cyber",
                    "explanation": "Declined",
                },
            )
        )
        generation = await client.generate(_request(), CREDENTIALS)
        assert generation.status == AIGenerationStatus.REFUSED
        assert generation.refusal == "Declined"
        assert generation.text is None

    @pytest.mark.asyncio
    async def test_stream_cut_before_the_end_is_unavailable(self):
        client = _generation_client(_stream('{"rows"', finished=False))
        with pytest.raises(AIProviderError) as error:
            await client.generate(_request(), CREDENTIALS)
        assert error.value.code == AIProviderErrorCode.UNAVAILABLE

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "error,expected",
        [
            (
                {"type": "overloaded_error", "message": "Overloaded"},
                AIProviderErrorCode.UNAVAILABLE,
            ),
            (
                {
                    "type": "rate_limit_error",
                    "message": "limit",
                    "details": {"error_code": "enforced_spend_limit_reached"},
                },
                AIProviderErrorCode.INSUFFICIENT_FUNDS,
            ),
        ],
    )
    async def test_error_inside_the_stream(self, error, expected):
        body = _sse(
            {"type": "message_start", "message": {"usage": {"input_tokens": 1}}},
            {"type": "error", "error": error},
        )
        client = _generation_client(_response(200, text=body))
        with pytest.raises(AIProviderError) as raised:
            await client.generate(_request(), CREDENTIALS)
        assert raised.value.code == expected

    @pytest.mark.asyncio
    async def test_rate_limit_inside_the_stream(self):
        body = _sse({"type": "error", "error": {"type": "rate_limit_error"}})
        client = _generation_client(_response(200, text=body))
        with pytest.raises(TooManyRequests):
            await client.generate(_request(), CREDENTIALS)

    @pytest.mark.asyncio
    async def test_removed_model_drops_the_cached_entry(self):
        client = _generation_client(
            _response(404, _error("not_found_error", f"model: {MODEL}")),
            _response(200, _model()),
            _stream("{}"),
        )
        with pytest.raises(AIProviderError) as error:
            await client.generate(_request(), CREDENTIALS)
        assert error.value.code == AIProviderErrorCode.MODEL_NOT_FOUND

        await client.generate(_request(), CREDENTIALS)
        assert _sent(client, 2)[1].endswith(f"/models/{MODEL}")


class TestAnthropicClientErrors:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "status,body,expected",
        [
            (
                401,
                _error("authentication_error", "invalid x-api-key"),
                AIProviderErrorCode.INVALID_CREDENTIALS,
            ),
            (
                403,
                _error("permission_error", "not allowed"),
                AIProviderErrorCode.INVALID_CREDENTIALS,
            ),
            (400, WORKSPACE_REQUIRED_ERROR, AIProviderErrorCode.INVALID_CREDENTIALS),
            (
                400,
                _error("invalid_request_error", "on hold", "organization_on_hold"),
                AIProviderErrorCode.INVALID_CREDENTIALS,
            ),
            (
                402,
                _error("billing_error", "Billing error"),
                AIProviderErrorCode.INSUFFICIENT_FUNDS,
            ),
            (
                400,
                _error(
                    "invalid_request_error",
                    "Your credit balance is too low to access the Anthropic API.",
                ),
                AIProviderErrorCode.INSUFFICIENT_FUNDS,
            ),
            (
                400,
                _error(
                    "invalid_request_error",
                    "You have reached your specified workspace API usage limits.",
                ),
                AIProviderErrorCode.INSUFFICIENT_FUNDS,
            ),
            (
                429,
                _error(
                    "rate_limit_error",
                    "You have reached your API usage limits",
                    "enforced_spend_limit_reached",
                ),
                AIProviderErrorCode.INSUFFICIENT_FUNDS,
            ),
            (
                400,
                _error("invalid_request_error", "prompt is too long"),
                AIProviderErrorCode.UNAVAILABLE,
            ),
            (
                413,
                _error("request_too_large", "Request exceeds the maximum size"),
                AIProviderErrorCode.UNAVAILABLE,
            ),
        ],
    )
    async def test_maps_api_errors_without_retrying(self, status, body, expected):
        client = _generation_client(_response(status, body))
        with pytest.raises(AIProviderError) as error:
            await client.generate(_request(), CREDENTIALS)
        assert error.value.code == expected
        assert client._session.request.call_count == 2

    @pytest.mark.asyncio
    async def test_invalid_request_keeps_the_api_message(self):
        client = _generation_client(
            _response(400, _error("invalid_request_error", "prompt is too long"))
        )
        with pytest.raises(AIProviderError) as error:
            await client.generate(_request(), CREDENTIALS)
        assert "prompt is too long" in error.value.details

    @pytest.mark.asyncio
    async def test_retries_overload_and_server_errors(self):
        client = _generation_client(
            _response(529, _error("overloaded_error", "Overloaded")),
            _response(500, _error("api_error", "Internal")),
            _stream("{}"),
        )
        generation = await client.generate(_request(), CREDENTIALS)
        assert generation.status == AIGenerationStatus.COMPLETED
        assert client._session.request.call_count == 4

    @pytest.mark.asyncio
    async def test_waits_the_retry_after_delay(self):
        client = _generation_client(
            _response(
                429,
                _error("rate_limit_error", "Rate limited"),
                headers={"retry-after": "2"},
            ),
            _stream("{}"),
        )
        with patch(
            "infrastructure.client.ai.http_ai_client.asyncio.sleep", new=AsyncMock()
        ) as sleep:
            await client.generate(_request(), CREDENTIALS)
        sleep.assert_awaited_once_with(2.0)

    @pytest.mark.asyncio
    async def test_long_retry_after_is_not_waited(self):
        client = _generation_client(
            _response(
                429,
                _error("rate_limit_error", "Rate limited", "ramp_limit_exceeded"),
                headers={"retry-after": "600"},
            )
        )
        with pytest.raises(TooManyRequests):
            await client.generate(_request(), CREDENTIALS)
        assert client._session.request.call_count == 2

    @pytest.mark.asyncio
    async def test_honours_should_retry_header(self):
        client = _generation_client(
            _response(
                500,
                _error("api_error", "Internal"),
                headers={"x-should-retry": "false"},
            )
        )
        with pytest.raises(AIProviderError) as error:
            await client.generate(_request(), CREDENTIALS)
        assert error.value.code == AIProviderErrorCode.UNAVAILABLE
        assert client._session.request.call_count == 2

    @pytest.mark.asyncio
    async def test_success_is_never_retried(self):
        client = _generation_client(
            _response(
                200,
                text=_stream("{}")._response.text,
                headers={"x-should-retry": "true"},
            )
        )
        generation = await client.generate(_request(), CREDENTIALS)
        assert generation.status == AIGenerationStatus.COMPLETED
        assert client._session.request.call_count == 2

    @pytest.mark.asyncio
    async def test_model_id_is_trimmed(self):
        client = _generation_client(_stream("{}"))
        await client.generate(
            AIGenerationRequest(
                model=f" {MODEL} ",
                messages=[AIMessage(role=AIMessageRole.USER, content="hello")],
            ),
            CREDENTIALS,
        )
        assert _sent(client)[1].endswith(f"/models/{MODEL}")
        assert _sent(client, 1)[2]["json"]["model"] == MODEL

    @pytest.mark.asyncio
    async def test_rate_limit_after_retries(self):
        limited = _response(429, _error("rate_limit_error", "Rate limited"))
        client = _generation_client(*[limited] * (AnthropicClient.MAX_RETRIES + 1))
        with pytest.raises(TooManyRequests):
            await client.generate(_request(), CREDENTIALS)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "failure", [httpx.ReadTimeout("slow"), httpx.ConnectError("offline")]
    )
    async def test_network_failures_are_unavailable(self, failure):
        client = _generation_client(failure)
        with pytest.raises(AIProviderError) as error:
            await client.generate(_request(), CREDENTIALS)
        assert error.value.code == AIProviderErrorCode.UNAVAILABLE


NULLABLE_ENUM_SCHEMA = AIJsonSchema(
    name="rows",
    schema={
        "type": "object",
        "additionalProperties": False,
        "required": ["rows"],
        "properties": {
            "rows": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["type", "enum", "note", "kind"],
                    "properties": {
                        "type": {"type": ["string", "null"], "enum": ["FEE", None]},
                        "enum": {"type": ["string", "null"]},
                        "note": {"type": ["string", "null"], "enum": ["A", 1, None]},
                        "kind": {"type": "string", "enum": ["BUY", "SELL"]},
                    },
                },
            }
        },
    },
)


class TestAnthropicClientStructuredSchema:
    @pytest.mark.asyncio
    async def test_nullable_enums_drop_the_type_list(self):
        client = _generation_client(_stream('{"rows": []}'))
        original = json.loads(json.dumps(NULLABLE_ENUM_SCHEMA.schema))
        await client.generate(
            _request(response_schema=NULLABLE_ENUM_SCHEMA), CREDENTIALS
        )

        schema = _sent(client, 1)[2]["json"]["output_config"]["format"]["schema"]
        properties = schema["properties"]["rows"]["items"]["properties"]
        assert properties == {
            "type": {"enum": ["FEE", None]},
            "enum": {"type": ["string", "null"]},
            "note": {"enum": ["A", None]},
            "kind": {"type": "string", "enum": ["BUY", "SELL"]},
        }
        assert schema["properties"]["rows"]["items"]["required"] == [
            "type",
            "enum",
            "note",
            "kind",
        ]
        assert NULLABLE_ENUM_SCHEMA.schema == original

    @pytest.mark.asyncio
    async def test_import_schemas_never_mix_enums_and_type_lists(self):
        def mixed(node) -> bool:
            if isinstance(node, list):
                return any(mixed(item) for item in node)
            if not isinstance(node, dict):
                return False
            if isinstance(node.get("type"), list) and "enum" in node:
                return True
            return any(mixed(value) for value in node.values())

        checked = 0
        for feature in (Feature.POSITION, Feature.TRANSACTIONS):
            for product, fields in TEMPLATE_FIELD_MATRIX.get(feature, {}).items():
                importable = import_schema_fields(
                    [f for f in fields if f.template_type != TemplateType.EXPORT]
                )
                for omit_empty in (False, True):
                    schema = build_schema(
                        importable,
                        product,
                        omit_empty=omit_empty,
                        balance=signed_amounts(feature, product),
                    )
                    client = _generation_client(_stream("{}"))
                    await client.generate(
                        _request(response_schema=AIJsonSchema("rows", schema)),
                        CREDENTIALS,
                    )
                    sent = _sent(client, 1)[2]["json"]["output_config"]["format"]
                    assert not mixed(sent["schema"]), (feature, product)
                    checked += 1
        assert checked > 0
