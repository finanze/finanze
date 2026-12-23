from application.ports.discarded_suggestion_port import DiscardedSuggestionPort
from application.use_cases.manual_holdings_common import ManualHoldingLedger
from domain.manual_holdings import SuggestionKind
from domain.splits import SPLIT_PRODUCT_TYPES, DiscardManualSplitRequest
from domain.use_cases.discard_manual_split import DiscardManualSplit


class DiscardManualSplitImpl(DiscardManualSplit):
    """Stops suggesting a split that does not concern the holding, as when its
    shares were already counted after it, or suggests it again."""

    def __init__(
        self,
        holding_ledger: ManualHoldingLedger,
        discarded_suggestion_port: DiscardedSuggestionPort,
    ):
        self._ledger = holding_ledger
        self._discarded = discarded_suggestion_port

    async def execute(self, request: DiscardManualSplitRequest) -> None:
        if request.product_type not in SPLIT_PRODUCT_TYPES:
            raise ValueError(f"It does not split: {request.product_type.value}")
        holding = await self._ledger.find(
            request.entity_id, request.product_type, request.entry_id
        )
        change = self._discarded.add if request.discarded else self._discarded.remove
        await change(
            SuggestionKind.SPLIT,
            holding.entity.id,
            holding.product_type,
            holding.asset_key,
            request.day,
        )
