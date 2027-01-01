from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from dateutil.tz import tzlocal

from application.ports.alternative_valuation_port import AlternativeValuationPort
from application.ports.networth_timeline_port import NetworthTimelinePort
from application.use_cases.alternative_valuation_common import (
    AlternativeValuationLedger,
)
from domain.dezimal import Dezimal
from domain.global_position import (
    AlternativeSnapshot,
    AlternativeStructure,
    AlternativeValuation,
    AlternativeValueSource,
)


def _ago(days: int) -> date:
    return datetime.now(tzlocal()).date() - timedelta(days=days)


def _snapshot(days_ago: int) -> AlternativeSnapshot:
    return AlternativeSnapshot(
        entry_id=uuid4(),
        date=_ago(days_ago),
        structure=AlternativeStructure.EQUITY,
        currency="EUR",
        amount=Dezimal(1000),
        pending_amount=Dezimal(1000),
        market_value=Dezimal(1000),
        value_source=AlternativeValueSource.COST,
        value_date=None,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "told, days_ago, recounted",
    [("value", 0, False), ("value", 5, True), ("end", 0, False), ("end", 1, True)],
)
async def test_the_net_worth_is_worked_out_again_only_if_a_past_day_changes(
    told, days_ago, recounted
):
    valuations = AsyncMock(spec=AlternativeValuationPort)
    valuation = AlternativeValuation(
        id=uuid4(),
        entity_id=uuid4(),
        asset_key="acme",
        date=_ago(days_ago),
        value=Dezimal(1500),
        pending_amount=Dezimal(1000),
    )
    valuations.get_by_entity.return_value = {"acme": [valuation]}
    valuations.get_snapshots.return_value = [_snapshot(9), _snapshot(4), _snapshot(0)]
    networth = AsyncMock(spec=NetworthTimelinePort)
    ledger = AlternativeValuationLedger(valuations, networth)

    if told == "value":
        await ledger.record(valuation)
    else:
        await ledger.close(valuation.entity_id, "acme", _ago(days_ago))

    assert networth.invalidate.await_count == recounted
