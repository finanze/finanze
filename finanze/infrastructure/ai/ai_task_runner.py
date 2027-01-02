import logging
from dataclasses import dataclass
from typing import Optional

from application.ports.ai_client import AIClient
from application.ports.external_integration_port import ExternalIntegrationPort
from domain.ai import (
    AIAttachment,
    AIClientFeature,
    AIGeneration,
    AIGenerationRequest,
    AIInputModality,
    AIJsonSchema,
    AIMessage,
    AIMessageRole,
    AIModel,
    AIModelCapability,
    AIReasoningEffort,
    AITask,
    supports_task,
)
from domain.dezimal import Dezimal
from domain.exception.exceptions import (
    AIProviderError,
    AIProviderErrorCode,
    TooManyRequests,
)
from domain.external_integration import (
    ExternalIntegrationId,
    ExternalIntegrationPayload,
)
from domain.settings import AIProviderEntry


@dataclass
class AICandidate:
    entry: AIProviderEntry
    client: AIClient
    credentials: ExternalIntegrationPayload
    # None when the provider tells nothing of it
    model: Optional[AIModel]

    def has(self, capability: AIModelCapability) -> bool:
        return self.model is not None and capability in self.model.capabilities


class AICandidateFailed(Exception):
    pass


class AITaskRunner:
    """Finds which of the models given for a task can do it now, and runs them."""

    def __init__(
        self,
        external_integration_port: ExternalIntegrationPort,
        clients: dict[ExternalIntegrationId, AIClient],
    ):
        self._external_integration_port = external_integration_port
        self._clients = clients
        self._no_vision: set[tuple[str, str]] = set()
        self._log = logging.getLogger(__name__)

    async def candidates(
        self,
        task: AITask,
        entries: list[AIProviderEntry],
        modality: Optional[AIInputModality] = None,
    ) -> list[AICandidate]:
        """In the order given, with the ones that may not read the attachment
        last."""
        supported, unknown = [], []
        for entry in entries:
            candidate = await self._candidate(task, entry, modality)
            if candidate is None:
                continue
            modalities = candidate.model.input_modalities if candidate.model else None
            if modality is None or modalities is not None:
                supported.append(candidate)
            else:
                unknown.append(candidate)
        return supported + unknown

    async def generate(
        self,
        candidate: AICandidate,
        prompt: str,
        instructions: str,
        schema: AIJsonSchema,
        max_output_tokens: int,
        attachments: Optional[list[AIAttachment]] = None,
        web_searches: Optional[int] = None,
        reasoning_effort: Optional[AIReasoningEffort] = None,
    ) -> AIGeneration:
        request = AIGenerationRequest(
            model=candidate.entry.model,
            messages=[
                AIMessage(
                    role=AIMessageRole.USER,
                    content=prompt,
                    attachments=attachments or [],
                )
            ],
            instructions=instructions,
            response_schema=schema,
            temperature=(
                Dezimal(0) if candidate.has(AIModelCapability.TEMPERATURE) else None
            ),
            max_output_tokens=max_output_tokens,
            upstream_provider=candidate.entry.upstreamProvider or None,
            web_searches=web_searches,
            reasoning_effort=(
                reasoning_effort if candidate.has(AIModelCapability.REASONING) else None
            ),
        )
        try:
            return await candidate.client.generate(request, candidate.credentials)
        except (AIProviderError, TooManyRequests) as e:
            if attachments and (
                candidate.model is None or candidate.model.input_modalities is None
            ):
                self._no_vision.add((candidate.entry.provider, candidate.entry.model))
            code = (
                e.code
                if isinstance(e, AIProviderError)
                else AIProviderErrorCode.RATE_LIMITED
            )
            raise AICandidateFailed(code.value) from e

    async def _candidate(
        self,
        task: AITask,
        entry: AIProviderEntry,
        modality: Optional[AIInputModality],
    ) -> Optional[AICandidate]:
        try:
            provider_id = ExternalIntegrationId(entry.provider)
        except ValueError:
            return None
        client = self._clients.get(provider_id)
        if client is None or AIClientFeature.GENERATION not in client.features():
            return None
        if modality is not None:
            if AIClientFeature.ATTACHMENTS not in client.features():
                return None
            if (entry.provider, entry.model) in self._no_vision:
                return None
        credentials = await self._external_integration_port.get_payload(provider_id)
        if credentials is None:
            return None
        try:
            model = await client.get_model(entry.model, credentials)
        except (AIProviderError, TooManyRequests):
            model = None
        if model is not None:
            if model.capabilities and not supports_task(model.capabilities, task):
                return None
            if (
                modality is not None
                and model.input_modalities is not None
                and modality not in model.input_modalities
            ):
                return None
        return AICandidate(entry, client, credentials, model)
