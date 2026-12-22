from datetime import timedelta

from application.ports.discarded_suggestion_port import DiscardedSuggestionPort
from application.ports.instrument_history_provider import InstrumentHistoryProvider
from application.ports.instrument_price_history_port import InstrumentPriceHistoryPort
from application.ports.position_port import PositionPort
from application.use_cases.instrument_history_common import InstrumentHistoryLoader
from application.use_cases.manual_holdings_common import (
    ManualHoldingLedger,
    instrument_of,
    share_counts,
    splits_of,
    today,
)
from application.use_cases.manual_split_common import (
    load_holding_saves,
    saves_after_split,
)
from domain.manual_holdings import ManualHoldingRequest, SuggestionKind
from domain.splits import (
    SPLIT_PRODUCT_TYPES,
    ManualSplits,
    SplitSuggestion,
    pending_splits,
)
from domain.use_cases.find_manual_splits import FindManualSplits


class FindManualSplitsImpl(FindManualSplits):
    """The splits a hand-kept stock or ETF went through while it was held that
    its shares do not show, to be confirmed before they change anything."""

    def __init__(
        self,
        holding_ledger: ManualHoldingLedger,
        position_port: PositionPort,
        discarded_suggestion_port: DiscardedSuggestionPort,
        instrument_history_provider: InstrumentHistoryProvider,
        instrument_price_history: InstrumentPriceHistoryPort,
    ):
        self._ledger = holding_ledger
        self._position_port = position_port
        self._discarded = discarded_suggestion_port
        self._history_loader = InstrumentHistoryLoader(
            instrument_history_provider, instrument_price_history
        )

    async def execute(self, request: ManualHoldingRequest) -> ManualSplits:
        if request.product_type not in SPLIT_PRODUCT_TYPES:
            raise ValueError(f"It does not split: {request.product_type.value}")
        holding = await self._ledger.find(
            request.entity_id, request.product_type, request.entry_id
        )
        result = ManualSplits()
        entry = holding.entry
        instrument = instrument_of(holding)
        if instrument is None:
            return result
        known = await load_holding_saves(self._ledger, self._position_port, holding)
        counts = share_counts(known.history, known.transactions)
        days = [record.day for record in counts.records[:1]]
        days += [move.day for move in counts.moves]
        yesterday = today() - timedelta(days=1)
        if not days or min(days) >= yesterday:
            return result
        reported = await self._history_loader.splits(
            {holding.asset_key: instrument},
            {holding.asset_key: (min(days), yesterday)},
            today(),
        )
        pending = pending_splits(
            splits_of(known.transactions), reported.get(holding.asset_key, {}), counts
        )
        if not pending:
            return result
        discarded = await self._discarded.get_days(
            SuggestionKind.SPLIT,
            holding.entity.id,
            holding.product_type,
            holding.asset_key,
        )
        for split in pending:
            saves = await saves_after_split(self._ledger, holding, known, split)
            after = next(
                (save for save in reversed(saves or []) if save.entry_id == entry.id),
                None,
            )
            if after is None:
                continue
            result.suggestions.append(
                SplitSuggestion(
                    split=split,
                    shares=entry.shares,
                    shares_after=after.shares,
                    market_value=entry.market_value,
                    market_value_after=after.market_value,
                    currency=entry.currency,
                    discarded=split.day in discarded,
                )
            )
        return result
