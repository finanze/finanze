import json
from datetime import datetime
from enum import Enum
from typing import Any, Optional
from uuid import UUID

from pydantic.dataclasses import dataclass

from domain.exception.exceptions import InvalidSavedCalculation

MAX_SAVED_CALCULATION_NAME_LENGTH = 80
MAX_SAVED_CALCULATION_DATA_LENGTH = 200_000


class SavedCalculationType(str, Enum):
    SAVINGS = "SAVINGS"
    RENTAL = "RENTAL"
    LOAN = "LOAN"


@dataclass
class SavedCalculation:
    """What was typed in a calculator, to go back to it later. The data is only
    understood by the calculator that wrote it, and holds no results."""

    id: Optional[UUID]
    type: SavedCalculationType
    name: str
    data: dict[str, Any]
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


def normalize_saved_calculation(calculation: SavedCalculation):
    calculation.name = calculation.name.strip()


def validate_saved_calculation(calculation: SavedCalculation):
    if not calculation.name:
        raise InvalidSavedCalculation("A name is required")
    if len(calculation.name) > MAX_SAVED_CALCULATION_NAME_LENGTH:
        raise InvalidSavedCalculation("Name is too long")
    if not calculation.data:
        raise InvalidSavedCalculation("There is nothing to save")
    try:
        length = len(json.dumps(calculation.data, allow_nan=False))
    except (TypeError, ValueError):
        raise InvalidSavedCalculation("Data is not valid JSON")
    if length > MAX_SAVED_CALCULATION_DATA_LENGTH:
        raise InvalidSavedCalculation("Data is too large")
