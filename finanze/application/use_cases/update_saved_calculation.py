from application.ports.saved_calculation_port import SavedCalculationPort
from domain.exception.exceptions import SavedCalculationNotFound
from domain.saved_calculation import (
    SavedCalculation,
    normalize_saved_calculation,
    validate_saved_calculation,
)
from domain.use_cases.update_saved_calculation import UpdateSavedCalculation


class UpdateSavedCalculationImpl(UpdateSavedCalculation):
    def __init__(self, saved_calculation_port: SavedCalculationPort):
        self._saved_calculation_port = saved_calculation_port

    async def execute(self, calculation: SavedCalculation) -> SavedCalculation:
        normalize_saved_calculation(calculation)
        validate_saved_calculation(calculation)
        existing = await self._saved_calculation_port.get_by_id(calculation.id)
        if existing is None or existing.type != calculation.type:
            raise SavedCalculationNotFound()
        calculation.created_at = existing.created_at
        return await self._saved_calculation_port.update(calculation)
