import json
import re
from typing import Optional
from urllib.parse import quote

from domain.ai import (
    AIClientFeature,
    AIDecisionAnswer,
    AIDecisionRequest,
    AIDecisionResult,
    AIGeneration,
    AIGenerationRequest,
    AIModel,
    AIModelCapability,
)
from domain.exception.exceptions import (
    AIProviderError,
    AIProviderErrorCode,
    IntegrationSetupError,
    IntegrationSetupErrorCode,
    TooManyRequests,
)
from domain.external_integration import ExternalIntegrationPayload
from infrastructure.client.ai.attachments import responses_input
from infrastructure.client.ai.http_ai_client import (
    REASONING_EFFORTS,
    HttpAIClient,
    to_dezimal,
)
from infrastructure.client.ai.input_modalities import openai_input_modalities
from infrastructure.client.ai.responses_api import (
    WEB_SEARCH_TOOL,
    parse_response_output,
)
from infrastructure.client.http.http_response import HttpResponse

INSUFFICIENT_QUOTA = "insufficient_quota"
DECISIONS_UNSUPPORTED_STATUSES = (400, 404, 422)
DECISIONS_PROBE_QUESTION = {
    "type": "predicate",
    "name": "probe",
    "instructions": "Is the input text non-empty?",
}

# The models API does not tell which ones can search
WEB_SEARCH_MODELS = re.compile(r"gpt-([5-9]|\d{2,})")

NON_TEXT_MODEL_PREFIXES = (
    "text-embedding",
    "tts",
    "whisper",
    "dall-e",
    "gpt-image",
    "chatgpt-image",
    "omni-moderation",
    "text-moderation",
    "sora",
    "babbage",
    "davinci",
    "computer-use",
)
NON_TEXT_MODEL_MARKERS = ("-realtime", "-transcribe", "-tts", "-audio", "-search-api")


def _is_text_model(model_id: str) -> bool:
    normalized = model_id.casefold()
    return not normalized.startswith(NON_TEXT_MODEL_PREFIXES) and not any(
        marker in normalized for marker in NON_TEXT_MODEL_MARKERS
    )


class OpenAIClient(HttpAIClient):
    PROVIDER_NAME = "OpenAI"
    BASE_URL = "https://api.openai.com/v1"

    def features(self) -> set[AIClientFeature]:
        return {
            AIClientFeature.GENERATION,
            AIClientFeature.DECISIONS,
            AIClientFeature.CUSTOM_MODELS,
            AIClientFeature.ATTACHMENTS,
        }

    async def setup(self, payload: ExternalIntegrationPayload):
        response = await self._request("GET", "/models", payload)
        if response.status in (401, 403):
            raise IntegrationSetupError(IntegrationSetupErrorCode.INVALID_CREDENTIALS)
        if response.status == 429:
            raise TooManyRequests()
        if not response.ok:
            self._log.error(f"Error validating OpenAI API key: {response.status}")
            response.raise_for_status()

    async def get_model(
        self, model_id: str, credentials: Optional[ExternalIntegrationPayload]
    ) -> Optional[AIModel]:
        response = await self._request(
            "GET", f"/models/{quote(model_id, safe='')}", credentials
        )
        if response.status == 404:
            return None
        await self._check(response)
        data = await response.json()
        capabilities = set()
        input_modalities = None
        if _is_text_model(model_id):
            capabilities.add(AIModelCapability.STRUCTURED_OUTPUT)
            if WEB_SEARCH_MODELS.match(model_id.casefold()):
                capabilities.add(AIModelCapability.WEB_SEARCH)
            input_modalities = openai_input_modalities(model_id)
            if await self._supports_decisions(model_id, credentials):
                capabilities.add(AIModelCapability.DECISIONS)
        return AIModel(
            id=data.get("id") or model_id,
            name=model_id,
            capabilities=capabilities,
            input_modalities=input_modalities,
        )

    async def decide(
        self, request: AIDecisionRequest, credentials: ExternalIntegrationPayload
    ) -> AIDecisionResult:
        body = {
            "model": request.model,
            "input": json.dumps(request.state, ensure_ascii=False),
            "questions": [
                {
                    "type": "choice",
                    "name": question.id,
                    "instructions": question.instructions,
                    "choices": [{"value": option} for option in question.options],
                }
                for question in request.questions
            ],
        }
        response = await self._send("POST", "/decisions", credentials, json=body)

        answers = {}
        refused = 0
        for answer in response.get("answers") or []:
            if not isinstance(answer, dict) or not answer.get("name"):
                continue
            if answer.get("type") == "refusal":
                refused += 1
                continue
            if answer.get("type") != "choice":
                continue
            probabilities = {
                str(item.get("value")): probability
                for item in answer.get("probabilities") or []
                if isinstance(item, dict)
                and (probability := to_dezimal(item.get("probability"))) is not None
            }
            answers[answer["name"]] = AIDecisionAnswer(
                choice=answer.get("choice"),
                confidence=to_dezimal(answer.get("confidence")),
                probabilities=probabilities,
            )
        if refused:
            self._log.warning(f"OpenAI refused {refused} decision questions")
        return AIDecisionResult(answers=answers)

    async def _supports_decisions(
        self, model_id: str, credentials: Optional[ExternalIntegrationPayload]
    ) -> bool:
        response = await self._request(
            "POST",
            "/decisions",
            credentials,
            json={
                "model": model_id,
                "input": "ping",
                "questions": [DECISIONS_PROBE_QUESTION],
            },
        )
        if response.status in DECISIONS_UNSUPPORTED_STATUSES:
            return False
        await self._check(response)
        return True

    async def generate(
        self, request: AIGenerationRequest, credentials: ExternalIntegrationPayload
    ) -> AIGeneration:
        if request.upstream_provider:
            raise AIProviderError(
                AIProviderErrorCode.UNSUPPORTED_OPERATION,
                "OpenAI does not support upstream providers",
            )
        body = {
            "model": request.model,
            "input": responses_input(request.messages),
            "store": False,
        }
        if request.instructions:
            body["instructions"] = request.instructions
        if request.response_schema is not None:
            body["text"] = {
                "format": {
                    "type": "json_schema",
                    "name": request.response_schema.name,
                    "strict": True,
                    "schema": request.response_schema.schema,
                }
            }
        if request.temperature is not None:
            body["temperature"] = float(request.temperature)
        if request.reasoning_effort is not None:
            body["reasoning"] = {"effort": REASONING_EFFORTS[request.reasoning_effort]}
        if request.max_output_tokens is not None:
            body["max_output_tokens"] = request.max_output_tokens

        if request.web_searches:
            body["tools"] = [WEB_SEARCH_TOOL]
            body["max_tool_calls"] = request.web_searches

        response = await self._send(
            "POST",
            "/responses",
            credentials,
            json=body,
            timeout=self._generation_timeout(request),
        )
        return parse_response_output(response)

    async def _should_retry(self, response: HttpResponse) -> bool:
        if response.status == 429 and await self._is_quota_error(response):
            return False
        return await super()._should_retry(response)

    async def _provider_error(self, response: HttpResponse) -> Optional[Exception]:
        if response.status == 429 and await self._is_quota_error(response):
            return AIProviderError(
                AIProviderErrorCode.INSUFFICIENT_FUNDS, "Insufficient OpenAI quota"
            )
        return None

    async def _is_quota_error(self, response: HttpResponse) -> bool:
        error = await self._error_body(response)
        return INSUFFICIENT_QUOTA in (error.get("code"), error.get("type"))
