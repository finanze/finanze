import hashlib
import json
import logging
import re
import unicodedata
from typing import Optional

from application.ports.ai_import_extractor import AIImportExtractor
from application.ports.config_port import ConfigPort
from domain.ai import (
    AIClientFeature,
    AIGenerationStatus,
    AIJsonSchema,
    AITask,
)
from domain.dezimal import Dezimal
from domain.importing import (
    AIImportExtraction,
    AIImportFailed,
    AIImportMetadata,
    AIImportRequest,
    ImportResultCode,
)
from domain.settings import SettingsSection, effective_ai_providers
from domain.template_fields import TemplateFieldType
from infrastructure.ai.ai_task_runner import (
    AICandidate,
    AICandidateFailed,
    AITaskRunner,
)
from infrastructure.ai_import.extracted_rows import (
    ExtractedRow,
    apply_balance_directions,
    drop_shared_refs,
    normalize_response,
)
from infrastructure.ai_import.import_document import (
    DocumentSegment,
    ImportDocument,
    ImportDocumentReader,
    fit_segments,
)
from infrastructure.ai_import.import_schema import (
    BALANCE_FIELD,
    REF_FIELD,
    SCHEMA_NAME,
    build_instructions,
    build_schema,
    import_schema_fields,
    signed_amounts,
)

MAX_ROWS = 2000
MAX_OUTPUT_TOKENS = 16_000
MAX_SPLIT_DEPTH = 2
SEGMENT_PROMPT = "Extract the rows from this part ({index}/{total}) of the document."
DOCUMENT_PROMPT = "Extract the rows from the attached document."
_NON_ALNUM = re.compile(r"[^0-9a-z]+")


def _normalized_name(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "").casefold()
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _NON_ALNUM.sub("", plain)


def _normalized_amount(value: str) -> str:
    try:
        return str(Dezimal(value).normalize())
    except Exception:
        return (value or "").strip()


def _fill_refs(fields: list[str], rows: list[list[str]]):
    if REF_FIELD not in fields:
        return
    index = {name: i for i, name in enumerate(fields)}
    ref_i = index[REF_FIELD]
    seen: dict[str, int] = {}
    for row in rows:
        if row[ref_i]:
            continue
        parts = [
            row[index["date"]][:10] if "date" in index else "",
            _normalized_amount(row[index["amount"]]) if "amount" in index else "",
            row[index["currency"]].upper() if "currency" in index else "",
            _normalized_name(row[index["name"]]) if "name" in index else "",
        ]
        digest = hashlib.sha256("|".join(parts).encode()).hexdigest()[:24]
        occurrence = seen.get(digest, 0)
        seen[digest] = occurrence + 1
        row[ref_i] = f"ai-{digest}" if occurrence == 0 else f"ai-{digest}-{occurrence}"


def _parse_rows(text: Optional[str]) -> list[dict]:
    if not text:
        raise ValueError("Empty response")
    body = json.loads(text)
    rows = body.get("rows") if isinstance(body, dict) else None
    if not isinstance(rows, list):
        raise ValueError("Missing rows")
    return [row for row in rows if isinstance(row, dict)]


class AIImportExtractorAdapter(AIImportExtractor):
    def __init__(
        self,
        config_port: ConfigPort,
        ai_task_runner: AITaskRunner,
        document_reader: ImportDocumentReader,
    ):
        self._config_port = config_port
        self._ai_task_runner = ai_task_runner
        self._document_reader = document_reader
        self._log = logging.getLogger(__name__)

    async def extract(self, request: AIImportRequest) -> AIImportExtraction:
        document = await self._document_reader.read(request.file)
        settings = await self._config_port.load_sections(
            {SettingsSection.AI, SettingsSection.IMPORTING}
        )
        import_config = settings.importing.ai if settings.importing else None
        entries = effective_ai_providers(
            settings.ai.providers if settings.ai else [],
            import_config.providers if import_config else [],
        )
        candidates = await self._ai_task_runner.candidates(
            AITask.IMPORTING, entries, document.modality
        )
        if not candidates:
            code = (
                ImportResultCode.AI_VISION_UNSUPPORTED
                if document.modality is not None
                and await self._ai_task_runner.candidates(AITask.IMPORTING, entries)
                else ImportResultCode.AI_UNAVAILABLE
            )
            raise AIImportFailed(code)

        schema_fields = import_schema_fields(request.fields)
        field_names = [field.field for field in schema_fields]
        balance = signed_amounts(request.feature, request.product)
        field_types = {field.field: field.type for field in schema_fields}
        if balance:
            field_types[BALANCE_FIELD] = TemplateFieldType.DECIMAL
        user_instructions = "\n".join(
            part.strip()
            for part in (
                import_config.instructions if import_config else None,
                request.instructions,
            )
            if part and part.strip()
        )

        last_error: Optional[str] = None
        for candidate in candidates:
            omit_empty = AIClientFeature.OPTIONAL_FIELDS in candidate.client.features()
            instructions = build_instructions(
                request.feature,
                request.product,
                schema_fields,
                user_instructions,
                omit_empty,
            )
            schema = AIJsonSchema(
                name=SCHEMA_NAME,
                schema=build_schema(
                    schema_fields, request.product, omit_empty, balance
                ),
            )
            try:
                rows, requests = await self._run(
                    candidate, document, instructions, schema, field_types
                )
            except AICandidateFailed as e:
                last_error = str(e)
                self._log.warning(
                    "AI import with %s:%s failed (%s), trying the next priority",
                    candidate.entry.provider,
                    candidate.entry.model,
                    last_error,
                )
                continue
            if not rows:
                raise AIImportFailed(ImportResultCode.AI_EXTRACTION_EMPTY)
            if balance:
                apply_balance_directions(rows)
            drop_shared_refs(rows)
            cells = [[row[name] for name in field_names] for row in rows]
            _fill_refs(field_names, cells)
            return AIImportExtraction(
                fields=field_names,
                rows=cells,
                metadata=AIImportMetadata(
                    provider=candidate.entry.provider,
                    model=candidate.entry.model,
                    rows=len(cells),
                    requests=requests,
                    pages=document.pages,
                    images=document.modality is not None,
                ),
            )

        raise AIImportFailed(ImportResultCode.AI_UNAVAILABLE, last_error)

    async def _run(
        self,
        candidate: AICandidate,
        document: ImportDocument,
        instructions: str,
        schema: AIJsonSchema,
        field_types: dict[str, TemplateFieldType],
    ) -> tuple[list[ExtractedRow], int]:
        segments = document.segments
        context_length = candidate.model.context_length if candidate.model else None
        if context_length:
            # About one text char per context token leaves room for the extracted rows
            segments = fit_segments(segments, context_length)
        rows: list[ExtractedRow] = []
        requests = 0
        total = len(segments)
        for index, segment in enumerate(segments, start=1):
            pending = [(segment, 0)]
            while pending:
                part, depth = pending.pop(0)
                requests += 1
                generation = await self._ai_task_runner.generate(
                    candidate,
                    self._prompt(part, index, total),
                    instructions,
                    schema,
                    MAX_OUTPUT_TOKENS,
                    part.attachments,
                )
                if (
                    generation.status == AIGenerationStatus.INCOMPLETE
                    and depth < MAX_SPLIT_DEPTH
                ):
                    halves = await self._document_reader.split(part)
                    if halves:
                        self._log.info(
                            "AI import output for part %d/%d was cut off, splitting it",
                            index,
                            total,
                        )
                        pending[:0] = [(half, depth + 1) for half in halves]
                        continue
                if generation.status != AIGenerationStatus.COMPLETED:
                    raise AICandidateFailed(generation.status.value)
                try:
                    rows += normalize_response(
                        _parse_rows(generation.text), field_types
                    )
                except ValueError as e:
                    raise AICandidateFailed("INVALID_RESPONSE") from e
                if len(rows) >= MAX_ROWS:
                    return rows[:MAX_ROWS], requests
        return rows, requests

    @staticmethod
    def _prompt(segment: DocumentSegment, index: int, total: int) -> str:
        header = (
            SEGMENT_PROMPT.format(index=index, total=total)
            if total > 1
            else DOCUMENT_PROMPT
        )
        if not segment.text:
            return header
        return f"{header}\n<document>\n{segment.text}\n</document>"
