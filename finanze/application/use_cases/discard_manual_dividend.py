from application.ports.discarded_suggestion_port import DiscardedSuggestionPort
from application.use_cases.manual_holdings_common import ManualHoldingLedger
from domain.dividends import DIVIDEND_PRODUCT_TYPES, DiscardManualDividendRequest
from domain.manual_holdings import SuggestionKind
from domain.use_cases.discard_manual_dividend import DiscardManualDividend


class DiscardManualDividendImpl(DiscardManualDividend):
    """Stops suggesting a dividend that was not received, as one taken in shares,
    or suggests it again."""

    def __init__(
        self,
        holding_ledger: ManualHoldingLedger,
        discarded_suggestion_port: DiscardedSuggestionPort,
    ):
        self._ledger = holding_ledger
        self._discarded = discarded_suggestion_port

    async def execute(self, request: DiscardManualDividendRequest) -> None:
        if request.product_type not in DIVIDEND_PRODUCT_TYPES:
            raise ValueError(f"It pays no dividends: {request.product_type.value}")
        holding = await self._ledger.find(
            request.entity_id, request.product_type, request.entry_id
        )
        change = self._discarded.add if request.discarded else self._discarded.remove
        await change(
            SuggestionKind.DIVIDEND,
            holding.entity.id,
            holding.product_type,
            holding.asset_key,
            request.ex_date,
        )
