"""What a split does to a hand-kept stock or ETF, worked out the same way to
suggest it and to apply it."""

from dataclasses import dataclass, replace
from typing import Optional

from application.ports.position_port import PositionPort
from application.use_cases.manual_holdings_common import (
    ManualHolding,
    ManualHoldingLedger,
    share_counts,
    splits_of,
    today,
    trade_of,
)
from domain.dividends import HeldShares
from domain.global_position import SavedHolding
from domain.manual_holding_entries import HoldingTx
from domain.manual_holdings import HoldingHistory
from domain.manual_lots import split_factor_from
from domain.splits import (
    ShareSplit,
    recorded_split,
    shows_split,
    split_saves,
)


@dataclass
class HoldingSaves:
    transactions: list[HoldingTx]
    history: HoldingHistory
    # every entry of the asset, by the day of the save
    saves: list[SavedHolding]


async def load_holding_saves(
    ledger: ManualHoldingLedger, position_port: PositionPort, holding: ManualHolding
) -> HoldingSaves:
    return HoldingSaves(
        transactions=await ledger.transactions(
            holding.entity.id, holding.product_type, holding.asset_key
        ),
        history=await ledger.history(
            holding.entity.id, holding.product_type, holding.asset_key
        ),
        saves=await position_port.get_manual_stock_saves(
            holding.entity.id, holding.asset_key
        ),
    )


def shown_already(known: HoldingSaves, split: ShareSplit) -> bool:
    return bool(
        shows_split(
            split.day,
            split.ratio,
            share_counts(known.history, known.transactions),
            splits_of(known.transactions),
            {},
        )
    )


async def saves_after_split(
    ledger: ManualHoldingLedger,
    holding: ManualHolding,
    known: HoldingSaves,
    split: ShareSplit,
) -> Optional[list[SavedHolding]]:
    """The saves from the day of the split on, as it leaves them. None when
    nothing says it was held then, or later sales would leave it owing shares."""
    if not known.history.records:
        return None
    followed = await ledger.followed_splits(
        holding.product_type, holding.asset_key, known.transactions, known.history
    )
    split_factor = split_factor_from(
        {
            day: ratio
            for day, ratio in followed.items()
            if not recorded_split(day, ratio, {split.day: split.ratio})
        }
    )
    held = HeldShares(
        known.history,
        [trade for tx in known.transactions if (trade := trade_of(tx))],
        split_factor,
    ).before(split.day)
    if held is None or held.shares <= 0:
        return None
    absent_since = known.history.absent_since
    manual_data = holding.entry.manual_data
    since_held = [
        save for save in known.saves if absent_since is None or save.day > absent_since
    ]
    last_day = max((save.day for save in since_held), default=None)
    if last_day is not None and last_day < split.day:
        # nothing was saved since, so the last one is what it shows today
        since_held += [
            replace(save, day=today()) for save in since_held if save.day == last_day
        ]
    saves = split_saves(
        since_held,
        split,
        held.shares,
        split_factor,
        tracked=bool(manual_data and manual_data.tracker_key),
    )
    if not saves or any(save.shares <= 0 for save in saves):
        return None
    return saves
