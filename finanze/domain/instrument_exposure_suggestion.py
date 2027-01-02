from typing import Optional

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from domain.file_upload import FileUpload
from domain.instrument_exposure import AIComposition, InstrumentExposure
from domain.settings import AIProviderEntry


@dataclass(config=ConfigDict(arbitrary_types_allowed=True))
class ExposureSuggestionRequest:
    key: str
    # None to go through the models of the settings in their order
    model: Optional[AIProviderEntry] = None
    web_search: bool = False
    # whether to read the document its entity links to
    entity_sheet: bool = False
    document: Optional[FileUpload] = None
    instructions: Optional[str] = None


@dataclass
class AIExposureAnswer:
    provider: str
    model: str
    composition: AIComposition
    as_of: Optional[str]
    links: list[str]
    web_searched: bool
    document_read: bool


@dataclass
class ExposureSuggestion:
    """What an AI proposes. Nothing of it is kept until the user accepts it."""

    key: str
    provider: str
    model: str
    web_searched: bool
    document_read: bool
    region: Optional[InstrumentExposure] = None
    sector: Optional[InstrumentExposure] = None
