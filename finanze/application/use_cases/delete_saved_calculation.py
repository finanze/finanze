from uuid import UUID

from application.ports.saved_calculation_port import SavedCalculationPort
from domain.exception.exceptions import SavedCalculationNotFound
from domain.use_cases.delete_saved_calculation import DeleteSavedCalculation


class DeleteSavedCalculationImpl(DeleteSavedCalculation):
    def __init__(self, saved_calculation_port: SavedCalculationPort):
        self._saved_calculation_port = saved_calculation_port

    async def execute(self, calculation_id: UUID):
        if await self._saved_calculation_port.get_by_id(calculation_id) is None:
            raise SavedCalculationNotFound()
        await self._saved_calculation_port.delete(calculation_id)
