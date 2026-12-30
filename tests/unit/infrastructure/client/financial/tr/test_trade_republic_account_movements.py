from datetime import date, datetime, time, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from domain.dezimal import Dezimal
from domain.fetch_pointer import FetchPointer, FetchPointerContext
from domain.fetch_result import FetchOptions
from domain.transactions import TxType
from infrastructure.client.entity.financial.tr.trade_republic_fetcher import (
    ACCOUNT_TXS_POINTER,
    FULL_HISTORY_POINTER,
    TradeRepublicFetcher,
)


def _options(pointer_threshold=None, full_history=True):
    context = FetchPointerContext(
        entity_id=uuid4(), entity_account_id=uuid4(), pointers={}
    )
    if pointer_threshold:
        keys = [ACCOUNT_TXS_POINTER] + ([FULL_HISTORY_POINTER] if full_history else [])
        for key in keys:
            context.pointers[key] = FetchPointer(
                entity_id=context.entity_id,
                entity_account_id=context.entity_account_id,
                key=key,
                threshold=pointer_threshold,
            )
    return FetchOptions(pointer_context=context)


def _event(event_id, event_type, value, title="Mercadona", status="EXECUTED"):
    return {
        "id": event_id,
        "title": title,
        "subtitle": None,
        "status": status,
        "eventType": event_type,
        "timestamp": "2026-09-20T10:15:00.000+0000",
        "amount": {"currency": "EUR", "value": value, "fractionDigits": 2},
    }


def _fetcher(movement_events, read_events=()):
    fetcher = TradeRepublicFetcher()
    fetcher._client = MagicMock()

    async def get_transactions(**kwargs):
        if kwargs.get("with_details") is False:
            return movement_events
        return list(read_events)

    fetcher._client.get_transactions = AsyncMock(side_effect=get_transactions)
    fetcher._client.get_user_info = AsyncMock(
        return_value={"cashAccount": {"iban": "DE00 1001 1001 0000 0000 01"}}
    )
    return fetcher


@pytest.mark.asyncio
async def test_maps_transfers_and_card_payments_as_account_movements():
    fetcher = _fetcher(
        [
            _event("card-1", "card_successful_transaction", -12.5, "  Mercadona  "),
            _event("in-1", "INCOMING_TRANSFER", 100, "Marcos Alvarez"),
            _event("pending-1", "CARD_SUCCESSFUL_TRANSACTION", -3, status="PENDING"),
            _event("known-1", "PAYMENT_OUTBOUND", -50),
            _event("order-1", "ORDER_EXECUTED", -200, "Apple"),
            _event("saveback-1", "benefits_saveback_execution", 5),
            _event("card-2", "CARD_TRANSACTION", -20, "Shop"),
            _event("card-3", "CARD_AFT", -300, "Other bank"),
            _event("card-4", "CARD_ORDER_FEE", -5, "Card"),
        ]
    )
    options = _options()

    result = await fetcher.transactions({"known-1"}, options)

    movements = result.account
    assert [(tx.ref, tx.type, tx.amount, tx.name) for tx in movements] == [
        ("card-1", TxType.OUTFLOW, Dezimal("12.5"), "Mercadona"),
        ("in-1", TxType.INFLOW, Dezimal("100"), "Marcos Alvarez"),
        ("card-2", TxType.OUTFLOW, Dezimal("20"), "Shop"),
        ("card-3", TxType.OUTFLOW, Dezimal("300"), "Other bank"),
        ("card-4", TxType.OUTFLOW, Dezimal("5"), "Card"),
    ]
    assert movements[0].date.tzinfo is not None
    assert {tx.iban for tx in movements} == {"DE00100110010000000001"}
    assert options.pointer_context.pointers[ACCOUNT_TXS_POINTER].threshold == (
        date.today()
    )
    movement_call = fetcher._client.get_transactions.await_args_list[-1]
    assert movement_call.kwargs["since"] is None


@pytest.mark.asyncio
async def test_rescans_settle_window_from_pointer():
    fetcher = _fetcher([])
    threshold = date.today() - timedelta(days=3)

    await fetcher.transactions(set(), _options(pointer_threshold=threshold))

    movement_call = fetcher._client.get_transactions.await_args_list[-1]
    assert movement_call.kwargs["since"] == datetime.combine(
        threshold - timedelta(days=10), time.min
    )


@pytest.mark.asyncio
async def test_reads_the_whole_history_once():
    old = _event("old-1", "CARD_AFT", -300)
    fetcher = _fetcher([old, _event("known-1", "PAYMENT_OUTBOUND", -50)], [old])
    options = _options(pointer_threshold=date.today(), full_history=False)

    result = await fetcher.transactions({"known-1"}, options)

    assert [tx.ref for tx in result.account] == ["old-1"]
    first, movements = fetcher._client.get_transactions.await_args_list
    assert first.kwargs["stop_at_registered"] is False
    assert movements.kwargs["since"] is None
    assert FULL_HISTORY_POINTER in options.pointer_context.pointers

    await fetcher.transactions({"known-1"}, options)

    first, movements = fetcher._client.get_transactions.await_args_list[2:]
    assert first.kwargs["stop_at_registered"] is True
    assert movements.kwargs["since"] is not None


@pytest.mark.asyncio
async def test_reads_the_history_again_when_it_was_cut_short():
    # the list has an event whose detail never came
    fetcher = _fetcher([_event("old-1", "ORDER_EXECUTED", -300)], [])
    options = _options(pointer_threshold=date.today(), full_history=False)

    await fetcher.transactions(set(), options)

    assert FULL_HISTORY_POINTER not in options.pointer_context.pointers
    assert ACCOUNT_TXS_POINTER in options.pointer_context.pointers


@pytest.mark.asyncio
async def test_movement_errors_keep_other_transactions_and_pointer():
    fetcher = TradeRepublicFetcher()
    fetcher._client = MagicMock()

    async def get_transactions(**kwargs):
        if kwargs.get("with_details") is False:
            raise RuntimeError("timeline down")
        return []

    fetcher._client.get_transactions = AsyncMock(side_effect=get_transactions)
    options = _options()

    result = await fetcher.transactions(set(), options)

    assert result.account == []
    assert result.incomplete
    assert options.pointer_context.pointers == {}
