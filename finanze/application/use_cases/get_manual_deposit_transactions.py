from application.ports.position_port import PositionPort
from application.ports.virtual_import_registry import VirtualImportRegistry
from application.use_cases.manual_deposit_common import (
    ManualDepositLedger,
    manual_deposits,
)
from application.use_cases.manual_historic_common import (
    find_investment_entry,
    load_manual_position,
)
from domain.exception.exceptions import ManualInvestmentNotFound
from domain.global_position import ProductType
from domain.manual_deposit import ManualDepositTransactionsRequest
from domain.transactions import DepositTx
from domain.use_cases.get_manual_deposit_transactions import (
    GetManualDepositTransactions,
)


class GetManualDepositTransactionsImpl(GetManualDepositTransactions):
    def __init__(
        self,
        position_port: PositionPort,
        virtual_import_registry: VirtualImportRegistry,
        deposit_ledger: ManualDepositLedger,
    ):
        self._position_port = position_port
        self._virtual_import_registry = virtual_import_registry
        self._deposit_ledger = deposit_ledger

    async def execute(
        self, request: ManualDepositTransactionsRequest
    ) -> list[DepositTx]:
        position = await load_manual_position(
            self._virtual_import_registry, self._position_port, request.entity_id
        )
        deposit = (
            find_investment_entry(position, ProductType.DEPOSIT, request.entry_id)
            if position is not None
            else None
        )
        if deposit is None:
            raise ManualInvestmentNotFound(request.entry_id)
        transactions = await self._deposit_ledger.deposit_transactions(
            request.entity_id
        )
        return ManualDepositLedger.linked_transactions(
            deposit, manual_deposits(position), transactions
        )
