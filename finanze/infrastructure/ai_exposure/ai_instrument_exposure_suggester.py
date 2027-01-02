import json
import logging
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from io import BytesIO
from typing import Optional

import httpx
from application.ports.config_port import ConfigPort
from application.ports.instrument_exposure_suggester import InstrumentExposureSuggester
from domain.ai import (
    AIAttachment,
    AIGenerationStatus,
    AIInputModality,
    AIModelCapability,
    AIReasoningEffort,
    AITask,
)
from domain.dezimal import Dezimal
from domain.exception.exceptions import AITaskFailed, AITaskFailure
from domain.file_upload import FileUpload
from domain.importing import AIImportFailed
from domain.instrument_exposure import (
    AIComposition,
    AssetBucket,
    ExposureBasis,
    HeldInstrument,
    Sector,
)
from domain.instrument_exposure_suggestion import (
    AIExposureAnswer,
    ExposureSuggestionRequest,
)
from domain.settings import SettingsSection
from infrastructure.ai.ai_task_runner import (
    AICandidate,
    AICandidateFailed,
    AITaskRunner,
)
from infrastructure.ai_exposure.exposure_schema import (
    EXPOSURE_SCHEMA,
    build_instructions,
    build_prompt,
)
from infrastructure.ai_import.import_document import PDF_MIME, ImportDocumentReader
from infrastructure.client.http.http_session import get_http_session

MAX_WEB_SEARCHES = 5
MAX_OUTPUT_TOKENS = 16_000
MAX_DOCUMENT_CHARS = 60_000
SHEET_TIMEOUT_SECONDS = 20
INVALID_RESPONSE = "INVALID_RESPONSE"
PDF_SIGNATURE = b"%PDF-"


@dataclass
class _Document:
    text: str = ""
    attachments: list[AIAttachment] = field(default_factory=list)
    modality: Optional[AIInputModality] = None


class AIInstrumentExposureSuggester(InstrumentExposureSuggester):
    def __init__(
        self,
        config_port: ConfigPort,
        ai_task_runner: AITaskRunner,
        document_reader: ImportDocumentReader,
    ):
        self._config_port = config_port
        self._ai_task_runner = ai_task_runner
        self._document_reader = document_reader
        self._session = get_http_session()
        self._log = logging.getLogger(__name__)

    async def suggest(
        self, instrument: HeldInstrument, request: ExposureSuggestionRequest
    ) -> AIExposureAnswer:
        document = await self._document(instrument, request)
        candidates = await self._candidates(
            request, document.modality if document else None
        )
        reason: Optional[str] = None
        for candidate in candidates:
            try:
                return await self._ask(candidate, instrument, request, document)
            except AICandidateFailed as e:
                reason = str(e)
                self._log.warning(
                    "AI exposure with %s:%s failed (%s)",
                    candidate.entry.provider,
                    candidate.entry.model,
                    reason,
                )
        raise AITaskFailed(AITaskFailure.MODEL_FAILED, reason)

    async def _candidates(
        self, request: ExposureSuggestionRequest, modality: Optional[AIInputModality]
    ) -> list[AICandidate]:
        if request.model is not None:
            entries = [request.model]
        else:
            settings = await self._config_port.load_sections({SettingsSection.AI})
            entries = settings.ai.providers if settings.ai else []

        task = AITask.INSTRUMENT_DATA
        candidates = await self._ai_task_runner.candidates(task, entries, modality)
        if not candidates:
            raise AITaskFailed(
                AITaskFailure.VISION_UNSUPPORTED
                if modality is not None
                and await self._ai_task_runner.candidates(task, entries)
                else AITaskFailure.NO_MODEL
            )
        if request.web_search:
            candidates.sort(key=lambda c: not c.has(AIModelCapability.WEB_SEARCH))
        return candidates

    async def _ask(
        self,
        candidate: AICandidate,
        instrument: HeldInstrument,
        request: ExposureSuggestionRequest,
        document: Optional[_Document],
    ) -> AIExposureAnswer:
        on_the_web = request.web_search and candidate.has(AIModelCapability.WEB_SEARCH)
        context_length = candidate.model.context_length if candidate.model else None
        text = document.text if document else ""
        generation = await self._ai_task_runner.generate(
            candidate,
            build_prompt(
                instrument,
                # About one text char per context token leaves room for the rest
                text[: min(MAX_DOCUMENT_CHARS, context_length or MAX_DOCUMENT_CHARS)],
                request.instructions,
            ),
            build_instructions(on_the_web, document is not None),
            EXPOSURE_SCHEMA,
            MAX_OUTPUT_TOKENS,
            document.attachments if document else None,
            MAX_WEB_SEARCHES if on_the_web else None,
            # With the least effort models answer from memory without searching
            AIReasoningEffort.MEDIUM,
        )
        if generation.status != AIGenerationStatus.COMPLETED:
            raise AICandidateFailed(generation.status.value)
        try:
            body = _answer(generation.text or "")
            composition = _composition(body)
        except (ValueError, TypeError, AttributeError, KeyError) as e:
            raise AICandidateFailed(INVALID_RESPONSE) from e

        as_of, links = body.get("as_of"), body.get("sources")
        return AIExposureAnswer(
            provider=candidate.entry.provider,
            model=candidate.entry.model,
            composition=composition,
            as_of=as_of if isinstance(as_of, str) else None,
            links=[link for link in links or [] if isinstance(link, str)],
            web_searched=on_the_web,
            document_read=document is not None,
        )

    async def _document(
        self, instrument: HeldInstrument, request: ExposureSuggestionRequest
    ) -> Optional[_Document]:
        if request.document is not None:
            try:
                return await self._read(request.document)
            except AIImportFailed as e:
                raise AITaskFailed(AITaskFailure.INVALID_DOCUMENT, e.code.value) from e
        if not request.entity_sheet or not instrument.sheet_url:
            return None

        sheet = await self._entity_sheet(instrument.sheet_url)
        # a scan would need a model that sees, for a document that tells little
        return sheet if sheet and sheet.text and sheet.modality is None else None

    async def _entity_sheet(self, url: str) -> Optional[_Document]:
        """It only helps, so without it the question goes on."""
        try:
            response = await self._session.get(
                url, timeout=SHEET_TIMEOUT_SECONDS, follow_redirects=True
            )
            data = await response.read() if response.ok else b""
            if data.lstrip()[:5] != PDF_SIGNATURE:
                self._log.info("The sheet of the instrument is not available")
                return None
            return await self._read(
                FileUpload(
                    filename="sheet.pdf",
                    content_type=PDF_MIME,
                    content_length=len(data),
                    data=BytesIO(data),
                )
            )
        except (httpx.HTTPError, httpx.InvalidURL, AIImportFailed) as e:
            self._log.warning(
                "Could not read the sheet of the instrument: %s", type(e).__name__
            )
            return None

    async def _read(self, upload: FileUpload) -> _Document:
        document = await self._document_reader.read(upload)
        return _Document(
            text="\n".join(s.text for s in document.segments if s.text),
            attachments=[a for s in document.segments for a in s.attachments],
            modality=document.modality,
        )


def _answer(text: str) -> dict:
    """The last object of the text: after searching some models tell what they
    did before answering."""
    decoder = json.JSONDecoder(parse_float=Decimal, parse_int=Decimal)
    answer, start = None, text.find("{")
    while start >= 0:
        try:
            answer, end = decoder.raw_decode(text, start)
        except ValueError:
            end = start + 1
        start = text.find("{", end)
    if answer is None:
        raise ValueError("No answer")
    return answer


def _weights(rows, codes: Optional[type[Enum]] = None) -> dict:
    weights: dict = {}
    for row in rows or []:
        code, weight = row["code"], row["weight"]
        if not isinstance(weight, Decimal):
            raise ValueError("Invalid weight")
        if codes is not None:
            code = codes(code)
        weights[code] = weights.get(code, Dezimal(0)) + Dezimal(weight)
    return weights


def _basis(value) -> Optional[ExposureBasis]:
    return ExposureBasis(value) if value in ExposureBasis.__members__ else None


def _composition(body: dict) -> AIComposition:
    return AIComposition(
        assets=_weights(body["assets"], AssetBucket),
        areas=_weights(body["areas"]),
        sectors=_weights(body["sectors"], Sector),
        assets_basis=_basis(body.get("assets_basis")),
        areas_basis=_basis(body.get("areas_basis")),
        sectors_basis=_basis(body.get("sectors_basis")),
    )
