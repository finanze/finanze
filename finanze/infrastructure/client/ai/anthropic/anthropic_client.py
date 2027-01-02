import hashlib
import time
from dataclasses import dataclass
from typing import Callable, Optional
from urllib.parse import quote

import httpx
from domain.ai import (
    AIAttachment,
    AIClientFeature,
    AIGeneration,
    AIGenerationRequest,
    AIGenerationStatus,
    AIInputModality,
    AIMessage,
    AIModel,
    AIModelCapability,
    AIUsage,
)
from domain.exception.exceptions import (
    AIProviderError,
    AIProviderErrorCode,
    IntegrationSetupError,
    IntegrationSetupErrorCode,
    TooManyRequests,
)
from domain.external_integration import ExternalIntegrationPayload
from infrastructure.client.ai.attachments import encode_attachment, is_image
from infrastructure.client.ai.http_ai_client import HttpAIClient
from infrastructure.client.ai.reasoning_levels import (
    REASONING_LEVEL_ORDER,
    pick_reasoning_level,
)
from infrastructure.client.ai.responses_api import parse_stream_events
from infrastructure.client.http.http_response import HttpResponse

API_VERSION = "2026-10-21"
DEFAULT_MAX_TOKENS = 16_000
MODELS_PAGE_SIZE = 1000
MAX_MODEL_PAGES = 5
MODEL_TTL_SECONDS = 600
MAX_RETRY_AFTER_SECONDS = 60
MAX_ERROR_DETAIL_LENGTH = 300
WEB_SEARCH_TOOL = "web_search_20250305"
WORKSPACE_HEADER = "anthropic-workspace-id"
ADMIN_KEY_PREFIX = "sk-ant-admin"
IMAGE_MEDIA_TYPES = frozenset({"image/jpeg", "image/png", "image/gif", "image/webp"})
PDF_MEDIA_TYPE = "application/pdf"
INCOMPLETE_STOP_REASONS = frozenset(
    {"max_tokens", "model_context_window_exceeded", "pause_turn", "tool_use"}
)
SPEND_LIMIT_CODES = frozenset(
    {
        "enforced_spend_limit_reached",
        "contract_spend_limit_reached",
        "linked_organization_spend_limit_reached",
        "linked_organization_billing_unavailable",
    }
)
DISABLED_ACCOUNT_CODES = frozenset(
    {"organization_on_hold", "claude_code_key_creator_not_member"}
)
USAGE_INPUT_KEYS = (
    "input_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)
# Running out of credits or reaching a spend limit set in the Console returns a 400 with no error code
BILLING_MARKERS = ("credit balance", "usage limits")


@dataclass(frozen=True)
class _ModelInfo:
    model: AIModel
    efforts: tuple[str, ...] = ()
    structured_outputs: bool = True
    max_tokens: Optional[int] = None


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _text_value(value) -> str:
    return value if isinstance(value, str) else ""


def _valid_header_value(value: str) -> bool:
    return (
        value.isascii()
        and value.isprintable()
        and not any(char.isspace() for char in value)
    )


def _positive(value) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def _supported(node, *path: str) -> bool:
    for key in path:
        node = node.get(key) if isinstance(node, dict) else None
    return isinstance(node, dict) and node.get("supported") is True


def _parse_model(data) -> Optional[_ModelInfo]:
    if not isinstance(data, dict):
        return None
    model_id = _text(data.get("id"))
    if not model_id or data.get("lifecycle") == "retired":
        return None

    capabilities = data.get("capabilities")
    if isinstance(capabilities, dict):
        structured_outputs = _supported(capabilities, "structured_outputs")
        efforts = (
            tuple(
                level
                for level in REASONING_LEVEL_ORDER
                if _supported(capabilities, "effort", level)
            )
            if _supported(capabilities, "effort")
            else ()
        )
        input_modalities = {AIInputModality.TEXT}
        if _supported(capabilities, "image_input"):
            input_modalities.add(AIInputModality.IMAGE)
        if _supported(capabilities, "pdf_input"):
            input_modalities.add(AIInputModality.DOCUMENT)
    else:
        # Every current model supports structured outputs, the rest stays unknown
        structured_outputs, efforts, input_modalities = True, (), None

    model_capabilities = set()
    if structured_outputs:
        model_capabilities.add(AIModelCapability.STRUCTURED_OUTPUT)
    if efforts:
        model_capabilities.add(AIModelCapability.REASONING)
    if _supported(capabilities, "server_tools", "web_search"):
        model_capabilities.add(AIModelCapability.WEB_SEARCH)
    return _ModelInfo(
        model=AIModel(
            id=model_id,
            name=_text(data.get("display_name")) or model_id,
            capabilities=model_capabilities,
            input_modalities=input_modalities,
            context_length=_positive(data.get("max_input_tokens")),
        ),
        efforts=efforts,
        structured_outputs=structured_outputs,
        max_tokens=_positive(data.get("max_tokens")),
    )


def _error_code(error: dict) -> Optional[str]:
    details = error.get("details")
    code = details.get("error_code") if isinstance(details, dict) else None
    return code if isinstance(code, str) else None


def _error_message(error: dict) -> str:
    message = error.get("message")
    return message if isinstance(message, str) else ""


def _is_workspace_error(error: dict) -> bool:
    message = _error_message(error).casefold()
    return WORKSPACE_HEADER in message or "workspace" in message


def _is_billing_error(status: Optional[int], error: dict) -> bool:
    error_type = error.get("type")
    if (
        _error_code(error) in SPEND_LIMIT_CODES
        or status == 402
        or error_type == "billing_error"
    ):
        return True
    message = _error_message(error).casefold()
    return error_type == "invalid_request_error" and any(
        marker in message for marker in BILLING_MARKERS
    )


def _api_error(status: Optional[int], error: dict) -> Exception:
    error_type = error.get("type")
    if _is_billing_error(status, error):
        return AIProviderError(
            AIProviderErrorCode.INSUFFICIENT_FUNDS,
            "Anthropic credits or spend limit reached",
        )
    if (
        _error_code(error) in DISABLED_ACCOUNT_CODES
        or status in (401, 403)
        or error_type in ("authentication_error", "permission_error")
        or WORKSPACE_HEADER in _error_message(error).casefold()
    ):
        return AIProviderError(
            AIProviderErrorCode.INVALID_CREDENTIALS,
            "Anthropic rejected the API key or its workspace",
        )
    if status == 404 or error_type == "not_found_error":
        if _is_workspace_error(error):
            return AIProviderError(
                AIProviderErrorCode.INVALID_CREDENTIALS,
                "Anthropic rejected the API key or its workspace",
            )
        return AIProviderError(
            AIProviderErrorCode.MODEL_NOT_FOUND,
            "The selected model is not available in Anthropic",
        )
    if status == 429 or error_type == "rate_limit_error":
        return TooManyRequests()
    if error_type == "invalid_request_error":
        detail = _error_message(error)[:MAX_ERROR_DETAIL_LENGTH]
        return AIProviderError(
            AIProviderErrorCode.UNAVAILABLE,
            f"Anthropic rejected the request: {detail or status}",
        )
    return AIProviderError(
        AIProviderErrorCode.UNAVAILABLE,
        f"Anthropic request failed ({status or error_type})",
    )


JSON_TYPE_CHECKS = {
    "string": lambda value: isinstance(value, str),
    "boolean": lambda value: isinstance(value, bool),
    "integer": lambda value: isinstance(value, int) and not isinstance(value, bool),
    "number": lambda value: (
        isinstance(value, (int, float)) and not isinstance(value, bool)
    ),
    "null": lambda value: value is None,
}


def _matches_types(value, types: list) -> bool:
    return any(JSON_TYPE_CHECKS.get(kind, lambda _: False)(value) for kind in types)


# Anthropic rejects an enum next to a list of types, such as a nullable enum, so the
# type list is dropped and the enum keeps only the values those types allowed
def _structured_schema(node):
    if isinstance(node, list):
        return [_structured_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    schema = {key: _structured_schema(value) for key, value in node.items()}
    types = schema.get("type")
    if isinstance(types, list) and isinstance(schema.get("enum"), list):
        del schema["type"]
        schema["enum"] = [
            value for value in schema["enum"] if _matches_types(value, types)
        ]
    return schema


def _retry_after(response: HttpResponse) -> Optional[float]:
    try:
        seconds = float(response.headers.get("retry-after"))
    except (TypeError, ValueError):
        return None
    return seconds if seconds >= 0 else None


def _attachment_block(
    attachment: AIAttachment, input_modalities: Optional[set[AIInputModality]]
) -> dict:
    if is_image(attachment):
        if attachment.mime_type not in IMAGE_MEDIA_TYPES:
            raise AIProviderError(
                AIProviderErrorCode.UNSUPPORTED_OPERATION,
                f"Anthropic does not accept {attachment.mime_type} images",
            )
        block_type, modality = "image", AIInputModality.IMAGE
    elif attachment.mime_type == PDF_MEDIA_TYPE:
        block_type, modality = "document", AIInputModality.DOCUMENT
    else:
        raise AIProviderError(
            AIProviderErrorCode.UNSUPPORTED_OPERATION,
            f"Anthropic does not accept {attachment.mime_type} attachments",
        )
    if input_modalities is not None and modality not in input_modalities:
        raise AIProviderError(
            AIProviderErrorCode.UNSUPPORTED_OPERATION,
            f"The selected Anthropic model does not accept {modality.value.lower()} input",
        )
    return {
        "type": block_type,
        "source": {
            "type": "base64",
            "media_type": attachment.mime_type,
            "data": encode_attachment(attachment),
        },
    }


def _content(
    message: AIMessage, input_modalities: Optional[set[AIInputModality]]
) -> str | list[dict]:
    if not message.attachments:
        return message.content
    blocks = [
        _attachment_block(attachment, input_modalities)
        for attachment in message.attachments
    ]
    if message.content:
        blocks.append({"type": "text", "text": message.content})
    return blocks


def _usage(usage: dict) -> Optional[AIUsage]:
    counts = {
        key: value
        for key, value in usage.items()
        if key in USAGE_INPUT_KEYS + ("output_tokens",) and isinstance(value, int)
    }
    if not counts:
        return None
    return AIUsage(
        input_tokens=sum(counts.get(key, 0) for key in USAGE_INPUT_KEYS),
        output_tokens=counts.get("output_tokens", 0),
    )


class AnthropicClient(HttpAIClient):
    PROVIDER_NAME = "Anthropic"
    BASE_URL = "https://api.anthropic.com/v1"
    REQUEST_TIMEOUT_SECONDS = 120.0
    RETRYABLE_STATUSES = (408, 409, 429, 500, 502, 503, 504, 529)

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        super().__init__()
        self._clock = clock
        self._models: dict[tuple[str, str], tuple[float, _ModelInfo]] = {}

    def features(self) -> set[AIClientFeature]:
        return {
            AIClientFeature.GENERATION,
            AIClientFeature.MODEL_LISTING,
            AIClientFeature.ATTACHMENTS,
        }

    async def setup(self, payload: ExternalIntegrationPayload):
        api_key = _text(payload.get("api_key"))
        workspace_id = _text(payload.get("workspace_id"))
        if (
            not api_key
            or not _valid_header_value(api_key)
            or api_key.startswith(ADMIN_KEY_PREFIX)
            or (workspace_id and not _valid_header_value(workspace_id))
        ):
            raise IntegrationSetupError(IntegrationSetupErrorCode.INVALID_CREDENTIALS)

        try:
            response = await self._request(
                "GET", "/models", payload, params={"limit": 1}
            )
        except AIProviderError as e:
            raise IntegrationSetupError(IntegrationSetupErrorCode.UNREACHABLE) from e
        if response.ok:
            self._models.clear()
            return

        error = await self._error_body(response)
        self._log.warning(
            f"Error validating Anthropic API key: {response.status} {error.get('type')} {_error_code(error)}"
        )
        if response.status == 429:
            raise TooManyRequests()
        raise IntegrationSetupError(
            self._setup_error_code(response.status, error, bool(workspace_id))
        )

    async def teardown(self, payload: Optional[ExternalIntegrationPayload] = None):
        self._models.clear()

    async def list_models(
        self, credentials: Optional[ExternalIntegrationPayload]
    ) -> list[AIModel]:
        self._require_key(credentials)
        infos: dict[str, _ModelInfo] = {}
        params = {"limit": MODELS_PAGE_SIZE}
        for _ in range(MAX_MODEL_PAGES):
            response = await self._request("GET", "/models", credentials, params=params)
            await self._check(response)
            page = await self._json(response)
            items = page.get("data")
            for item in items if isinstance(items, list) else []:
                info = _parse_model(item)
                if info is not None and info.model.id not in infos:
                    infos[info.model.id] = info
            last_id = page.get("last_id")
            if page.get("has_more") is not True or not isinstance(last_id, str):
                break
            params = {"limit": MODELS_PAGE_SIZE, "after_id": last_id}

        fetched_at = self._clock()
        key = self._cache_key(credentials)
        for model_id, info in infos.items():
            self._models[(key, model_id)] = (fetched_at, info)
        return [info.model for info in infos.values()]

    async def get_model(
        self, model_id: str, credentials: Optional[ExternalIntegrationPayload]
    ) -> Optional[AIModel]:
        info = await self._model_info(model_id, credentials)
        return info.model if info else None

    async def generate(
        self, request: AIGenerationRequest, credentials: ExternalIntegrationPayload
    ) -> AIGeneration:
        if request.upstream_provider:
            raise AIProviderError(
                AIProviderErrorCode.UNSUPPORTED_OPERATION,
                "Anthropic does not support upstream providers",
            )
        model_id = _text(request.model)
        info = await self._model_info(model_id, credentials)
        if info is None:
            raise AIProviderError(
                AIProviderErrorCode.MODEL_NOT_FOUND,
                f"Model {model_id} is not available in Anthropic",
            )

        max_tokens = request.max_output_tokens or DEFAULT_MAX_TOKENS
        if info.max_tokens:
            max_tokens = min(max_tokens, info.max_tokens)
        input_modalities = info.model.input_modalities
        body = {
            "model": model_id,
            "max_tokens": max_tokens,
            "messages": [
                {
                    "role": message.role.value.lower(),
                    "content": _content(message, input_modalities),
                }
                for message in request.messages
            ],
            "stream": True,
        }
        if request.instructions:
            body["system"] = request.instructions

        output_config = {}
        if request.response_schema is not None:
            if not info.structured_outputs:
                raise AIProviderError(
                    AIProviderErrorCode.UNSUPPORTED_OPERATION,
                    f"Model {model_id} does not support structured outputs",
                )
            output_config["format"] = {
                "type": "json_schema",
                "schema": _structured_schema(request.response_schema.schema),
            }
        if request.reasoning_effort is not None:
            effort = pick_reasoning_level(info.efforts, request.reasoning_effort)
            if effort:
                output_config["effort"] = effort
        if output_config:
            body["output_config"] = output_config

        if request.web_searches:
            body["tools"] = [
                {
                    "type": WEB_SEARCH_TOOL,
                    "name": "web_search",
                    "max_uses": request.web_searches,
                }
            ]

        response = await self._request(
            "POST",
            "/messages",
            credentials,
            json=body,
            timeout=self._generation_timeout(request),
        )
        try:
            await self._check(response)
        except AIProviderError as e:
            if e.code == AIProviderErrorCode.MODEL_NOT_FOUND:
                self._models.pop((self._cache_key(credentials), model_id), None)
            raise
        return self._stream_result(await response.text())

    def _headers(self, credentials: Optional[ExternalIntegrationPayload]) -> dict:
        headers = {"anthropic-version": API_VERSION}
        api_key = _text((credentials or {}).get("api_key"))
        if api_key:
            headers["x-api-key"] = api_key
        workspace_id = _text((credentials or {}).get("workspace_id"))
        if workspace_id:
            headers[WORKSPACE_HEADER] = workspace_id
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        credentials: Optional[ExternalIntegrationPayload],
        **kwargs,
    ) -> HttpResponse:
        try:
            return await super()._request(method, path, credentials, **kwargs)
        except httpx.TransportError as e:
            self._log.warning(f"Could not reach Anthropic: {type(e).__name__}")
            raise AIProviderError(
                AIProviderErrorCode.UNAVAILABLE, "Could not reach Anthropic"
            ) from e

    async def _should_retry(self, response: HttpResponse) -> bool:
        should_retry = (response.headers.get("x-should-retry") or "").casefold()
        if response.ok or should_retry == "false":
            return False
        if response.status == 429:
            if _error_code(await self._error_body(response)) in SPEND_LIMIT_CODES:
                return False
            retry_after = _retry_after(response)
            if retry_after is not None and retry_after > MAX_RETRY_AFTER_SECONDS:
                return False
        return should_retry == "true" or response.status in self.RETRYABLE_STATUSES

    def _retry_delay(self, response: HttpResponse, attempt: int) -> float:
        retry_after = _retry_after(response)
        if retry_after is not None and retry_after <= MAX_RETRY_AFTER_SECONDS:
            return retry_after
        return super()._retry_delay(response, attempt)

    async def _provider_error(self, response: HttpResponse) -> Optional[Exception]:
        return _api_error(response.status, await self._error_body(response))

    @staticmethod
    def _setup_error_code(
        status: int, error: dict, has_workspace: bool
    ) -> IntegrationSetupErrorCode:
        code = _error_code(error)
        if WORKSPACE_HEADER in _error_message(error).casefold():
            return (
                IntegrationSetupErrorCode.INVALID_CREDENTIALS
                if has_workspace
                else IntegrationSetupErrorCode.WORKSPACE_REQUIRED
            )
        if status in (401, 404) or code == "claude_code_key_creator_not_member":
            return IntegrationSetupErrorCode.INVALID_CREDENTIALS
        if (
            status == 403
            or code == "organization_on_hold"
            or _is_billing_error(status, error)
        ):
            return IntegrationSetupErrorCode.NOT_ENTITLED
        if status >= 500:
            return IntegrationSetupErrorCode.UNREACHABLE
        return IntegrationSetupErrorCode.UNKNOWN

    @staticmethod
    def _require_key(credentials: Optional[ExternalIntegrationPayload]):
        if not _text((credentials or {}).get("api_key")):
            raise AIProviderError(
                AIProviderErrorCode.INVALID_CREDENTIALS, "Anthropic is not connected"
            )

    @staticmethod
    def _cache_key(credentials: Optional[ExternalIntegrationPayload]) -> str:
        identity = "\0".join(
            _text((credentials or {}).get(field))
            for field in ("api_key", "workspace_id")
        )
        return hashlib.sha256(identity.encode("utf-8")).hexdigest()

    async def _json(self, response: HttpResponse) -> dict:
        try:
            body = await response.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise AIProviderError(
                AIProviderErrorCode.UNAVAILABLE,
                "Anthropic returned an unexpected response",
            )
        return body

    async def _model_info(
        self, model_id: str, credentials: Optional[ExternalIntegrationPayload]
    ) -> Optional[_ModelInfo]:
        self._require_key(credentials)
        model_id = _text(model_id)
        if not model_id:
            return None
        key = (self._cache_key(credentials), model_id)
        cached = self._models.get(key)
        if cached is not None and self._clock() - cached[0] < MODEL_TTL_SECONDS:
            return cached[1]

        response = await self._request(
            "GET", f"/models/{quote(model_id, safe='')}", credentials
        )
        if response.status == 404 and not _is_workspace_error(
            await self._error_body(response)
        ):
            self._models.pop(key, None)
            return None
        await self._check(response)
        info = _parse_model(await self._json(response))
        if info is None:
            self._models.pop(key, None)
            return None
        self._models[key] = (self._clock(), info)
        return info

    def _stream_result(self, body: str) -> AIGeneration:
        texts: dict[int, list[str]] = {}
        usage: dict = {}
        stop_reason = None
        stop_details = None
        finished = False
        for event in parse_stream_events(body):
            kind = event.get("type")
            index = event.get("index")
            if kind == "message_start":
                message = event.get("message")
                if isinstance(message, dict) and isinstance(message.get("usage"), dict):
                    usage.update(message["usage"])
            elif kind == "content_block_start":
                block = event.get("content_block")
                if isinstance(index, int) and isinstance(block, dict):
                    if block.get("type") == "text":
                        texts[index] = [_text_value(block.get("text"))]
                    elif block.get("type") == "web_search_tool_result":
                        # what it said until then was about its searches
                        texts.clear()
            elif kind == "content_block_delta":
                delta = event.get("delta")
                parts = texts.get(index) if isinstance(index, int) else None
                if (
                    parts is not None
                    and isinstance(delta, dict)
                    and delta.get("type") == "text_delta"
                ):
                    parts.append(_text_value(delta.get("text")))
            elif kind == "message_delta":
                delta = event.get("delta")
                if isinstance(delta, dict):
                    stop_reason = delta.get("stop_reason") or stop_reason
                    stop_details = delta.get("stop_details") or stop_details
                if isinstance(event.get("usage"), dict):
                    usage.update(
                        {
                            key: value
                            for key, value in event["usage"].items()
                            if value is not None
                        }
                    )
            elif kind == "message_stop":
                finished = True
            elif kind == "error":
                error = event.get("error")
                error = error if isinstance(error, dict) else {}
                self._log.warning(
                    f"Anthropic stream failed: {error.get('type')} {_error_code(error)}"
                )
                raise _api_error(None, error)

        if not finished:
            raise AIProviderError(
                AIProviderErrorCode.UNAVAILABLE,
                "Anthropic stream ended before the response completed",
            )

        text = "".join("".join(texts[index]) for index in sorted(texts)) or None
        if stop_reason == "refusal":
            details = stop_details if isinstance(stop_details, dict) else {}
            explanation = details.get("explanation")
            self._log.warning(
                f"Anthropic refused the request: {details.get('category')}"
            )
            return AIGeneration(
                status=AIGenerationStatus.REFUSED,
                refusal=explanation if isinstance(explanation, str) else text,
                usage=_usage(usage),
            )
        return AIGeneration(
            status=AIGenerationStatus.INCOMPLETE
            if stop_reason in INCOMPLETE_STOP_REASONS
            else AIGenerationStatus.COMPLETED,
            text=text,
            usage=_usage(usage),
        )
