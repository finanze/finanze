from uuid import UUID

from application.mixins.atomic_use_case import AtomicUCMixin
from application.ports.alternative_valuation_port import AlternativeValuationPort
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.use_cases.alternative_valuation_common import (
    AlternativeValuationLedger,
)
from domain.exception.exceptions import AlternativeValuationNotFound
from domain.use_cases.delete_alternative_valuation import DeleteAlternativeValuation


class DeleteAlternativeValuationImpl(DeleteAlternativeValuation, AtomicUCMixin):
    def __init__(
        self,
        valuation_port: AlternativeValuationPort,
        valuation_ledger: AlternativeValuationLedger,
        transaction_handler_port: TransactionHandlerPort,
    ):
        AtomicUCMixin.__init__(self, transaction_handler_port)
        self._valuation_port = valuation_port
        self._valuation_ledger = valuation_ledger

    async def execute(self, valuation_id: UUID):
        valuation = await self._valuation_port.get_by_id(valuation_id)
        if valuation is None:
            raise AlternativeValuationNotFound(valuation_id)
        await self._valuation_ledger.discard(valuation)
