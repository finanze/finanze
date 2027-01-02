import json
from typing import Optional

from domain.dezimal import Dezimal
from domain.file_upload import FileUpload
from domain.instrument_exposure import (
    AIExposureOrigin,
    ExposureBasis,
    ExposureDimension,
    ManualExposureRequest,
    ai_origin,
)
from domain.instrument_exposure_suggestion import ExposureSuggestionRequest
from domain.settings import AIProviderEntry

MAX_INSTRUCTIONS_LENGTH = 1000


def _map_key(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("key must be a string")
    return value.strip().upper()


def _map_origin(origin) -> Optional[AIExposureOrigin]:
    if origin is None:
        return None
    if not isinstance(origin, dict):
        raise ValueError("ai must be a JSON object")
    provider, model = origin.get("provider"), origin.get("model")
    links = origin.get("links") or []
    if not all(isinstance(text, str) and text for text in (provider, model)):
        raise ValueError("ai needs its provider and model")
    if not isinstance(links, list) or not all(isinstance(link, str) for link in links):
        raise ValueError("links must be a list of strings")
    return ai_origin(
        provider=provider,
        model=model,
        basis=ExposureBasis(origin.get("basis")),
        as_of=origin.get("as_of"),
        links=links,
        # it was already settled when it was proposed
        has_read=True,
    )


def map_manual_exposure(body: dict) -> ManualExposureRequest:
    if not isinstance(body, dict):
        raise ValueError("Body must be a JSON object")
    key = _map_key(body.get("key"))
    weights = body.get("weights")
    if weights is not None:
        if not isinstance(weights, dict):
            raise ValueError("weights must be a JSON object")
        weights = {code: Dezimal(str(weight)) for code, weight in weights.items()}
    return ManualExposureRequest(
        key=key,
        dimension=ExposureDimension(body.get("dimension")),
        weights=weights,
        ai=_map_origin(body.get("ai")),
    )


def map_exposure_suggestion_request(form, file) -> ExposureSuggestionRequest:
    instructions = (form.get("instructions") or "").strip() or None
    if instructions and len(instructions) > MAX_INSTRUCTIONS_LENGTH:
        raise ValueError("Instructions too long")
    model = json.loads(form["model"]) if form.get("model") else None
    if model is not None and not isinstance(model, dict):
        raise ValueError("model must be a JSON object")
    return ExposureSuggestionRequest(
        key=_map_key(form.get("key")),
        model=AIProviderEntry(**model) if model else None,
        web_search=form.get("webSearch") == "true",
        entity_sheet=form.get("entitySheet") == "true",
        document=(
            FileUpload(
                filename=file.filename or "",
                content_type=file.content_type or "",
                content_length=file.content_length or 0,
                data=file.stream,
            )
            if file
            else None
        ),
        instructions=instructions,
    )
