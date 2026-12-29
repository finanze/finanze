from typing import Optional
from uuid import UUID

from domain.saved_calculation import SavedCalculation, SavedCalculationType


def map_saved_calculation(
    body: dict, calculation_id: Optional[UUID] = None
) -> SavedCalculation:
    if not isinstance(body, dict):
        raise ValueError("Body must be a JSON object")
    name = body.get("name")
    if not isinstance(name, str):
        raise ValueError("name must be a string")
    data = body.get("data")
    if not isinstance(data, dict):
        raise ValueError("data must be a JSON object")
    return SavedCalculation(
        id=calculation_id,
        type=SavedCalculationType(body.get("type")),
        name=name,
        data=data,
    )
