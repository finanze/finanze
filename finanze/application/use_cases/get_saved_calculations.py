from application.ports.saved_calculation_port import SavedCalculationPort
from domain.saved_calculation import SavedCalculation
from domain.use_cases.get_saved_calculations import GetSavedCalculations


class GetSavedCalculationsImpl(GetSavedCalculations):
    def __init__(self, saved_calculation_port: SavedCalculationPort):
        self._saved_calculation_port = saved_calculation_port

    async def execute(self) -> list[SavedCalculation]:
        return await self._saved_calculation_port.get_all()
