from application.ports.saved_calculation_port import SavedCalculationPort
from domain.saved_calculation import (
    SavedCalculation,
    normalize_saved_calculation,
    validate_saved_calculation,
)
from domain.use_cases.create_saved_calculation import CreateSavedCalculation


class CreateSavedCalculationImpl(CreateSavedCalculation):
    def __init__(self, saved_calculation_port: SavedCalculationPort):
        self._saved_calculation_port = saved_calculation_port

    async def execute(self, calculation: SavedCalculation) -> SavedCalculation:
        calculation.id = None
        normalize_saved_calculation(calculation)
        validate_saved_calculation(calculation)
        return await self._saved_calculation_port.save(calculation)
