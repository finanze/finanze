from datetime import date, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from dateutil.tz import tzlocal

from application.use_cases.manual_deposit_common import ManualDepositLedger
from domain.dezimal import Dezimal
from domain.entity import Entity, EntityOrigin, EntityType
from domain.fetch_record import DataSource
from domain.global_position import Deposit, Deposits, GlobalPosition, ProductType
from domain.manual_deposit import DEPOSIT_TX_REF_PREFIX
from domain.transactions import DepositTx, Transactions, TxType


def _entity():
    return Entity(
        id=uuid4(),
        name="Bank",
        natural_id=None,
        type=EntityType.FINANCIAL_INSTITUTION,
        origin=EntityOrigin.MANUAL,
        icon_url=None,
    )


def _deposit(
    amount="5000",
    creation=date(2025, 1, 1),
    maturity=date(2025, 7, 1),
    name="Term deposit",
    currency="EUR",
    rate="0.02",
    entry_id=None,
):
    return Deposit(
        id=entry_id,
        name=name,
        amount=Dezimal(amount),
        currency=currency,
        interest_rate=Dezimal(rate),
        creation=datetime(creation.year, creation.month, creation.day),
        maturity=maturity,
        source=DataSource.MANUAL,
    )


def _position(entity, deposits):
    return GlobalPosition(
        id=uuid4(),
        entity=entity,
        products={ProductType.DEPOSIT: Deposits(deposits)},
    )


def _tx(
    entity,
    tx_type,
    day,
    amount,
    ref=None,
    name="Term deposit",
    currency="EUR",
):
    return DepositTx(
        id=uuid4(),
        ref=ref or f"{DEPOSIT_TX_REF_PREFIX}{uuid4().hex}",
        name=name,
        amount=Dezimal(amount),
        currency=currency,
        type=tx_type,
        date=datetime(day.year, day.month, day.day, tzinfo=tzlocal()),
        entity=entity,
        source=DataSource.MANUAL,
        product_type=ProductType.DEPOSIT,
        fees=Dezimal(0),
        retentions=Dezimal(0),
    )


def _ledger(transactions, position_port=None, networth_port=None):
    transaction_port = AsyncMock()
    transaction_port.get_by_entity_and_source.return_value = Transactions(
        investment=list(transactions), account=[]
    )
    ledger = ManualDepositLedger(
        transaction_port,
        AsyncMock(),
        position_port=position_port,
        networth_timeline_port=networth_port,
    )
    return ledger, transaction_port


def _saved(transaction_port) -> list[DepositTx]:
    return [
        tx
        for call in transaction_port.save.await_args_list
        for tx in call.args[0].investment
    ]


def _deleted(transaction_port) -> list:
    return [call.args[0] for call in transaction_port.delete_by_id.await_args_list]


class TestPairEdits:
    def test_pairs_by_the_id_the_client_sent_back(self):
        entity = _entity()
        stored = _deposit(entry_id=uuid4())
        edited = _deposit(amount="6000", entry_id=stored.id)

        edits, removed = ManualDepositLedger.pair_edits(
            _position(entity, [stored]), _position(entity, [edited])
        )

        assert [(edit.previous, edit.current) for edit in edits] == [(stored, edited)]
        assert removed == []

    def test_a_stale_id_still_pairs_an_unchanged_deposit(self):
        entity = _entity()
        stored = _deposit(entry_id=uuid4())
        resent = _deposit(entry_id=uuid4())

        edits, removed = ManualDepositLedger.pair_edits(
            _position(entity, [stored]), _position(entity, [resent])
        )

        assert edits[0].previous is stored
        assert removed == []

    def test_new_and_removed_deposits(self):
        entity = _entity()
        stored = _deposit(entry_id=uuid4())
        added = _deposit(amount="300", creation=date(2025, 2, 1))

        edits, removed = ManualDepositLedger.pair_edits(
            _position(entity, [stored]), _position(entity, [added])
        )

        assert edits[0].previous is None
        assert removed == [stored]


class TestSync:
    @pytest.mark.asyncio
    async def test_records_the_investment_of_a_new_deposit(self):
        entity = _entity()
        ledger, port = _ledger([])
        deposit = _deposit()
        edits, removed = ManualDepositLedger.pair_edits(
            None, _position(entity, [deposit])
        )

        changes = await ledger.sync(entity, edits, removed, True, set())

        [created] = _saved(port)
        assert created.type == TxType.INVESTMENT
        assert created.amount == Dezimal(5000)
        assert created.date == datetime(2025, 1, 1, tzinfo=tzlocal())
        assert created.name == "Term deposit"
        assert created.ref.startswith(DEPOSIT_TX_REF_PREFIX)
        assert created.net_amount == Dezimal(5000)
        assert changes.created == [created.id]

    @pytest.mark.asyncio
    async def test_toggle_off_records_nothing(self):
        entity = _entity()
        ledger, port = _ledger([])
        edits, removed = ManualDepositLedger.pair_edits(
            None, _position(entity, [_deposit()])
        )

        changes = await ledger.sync(entity, edits, removed, False, set())

        port.save.assert_not_awaited()
        assert changes.created == []

    @pytest.mark.asyncio
    async def test_an_existing_investment_is_not_recorded_twice(self):
        entity = _entity()
        existing = _tx(entity, TxType.INVESTMENT, date(2025, 1, 1), "5000")
        ledger, port = _ledger([existing])
        edits, removed = ManualDepositLedger.pair_edits(
            None, _position(entity, [_deposit()])
        )

        await ledger.sync(entity, edits, removed, True, set())

        port.save.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_the_investment_follows_an_edit(self):
        entity = _entity()
        stored = _deposit(entry_id=uuid4())
        investment = _tx(entity, TxType.INVESTMENT, date(2025, 1, 1), "5000")
        ledger, port = _ledger([investment])
        edited = _deposit(
            amount="6000",
            creation=date(2025, 1, 3),
            name="Renamed",
            currency="USD",
            entry_id=stored.id,
        )
        edits, removed = ManualDepositLedger.pair_edits(
            _position(entity, [stored]), _position(entity, [edited])
        )

        changes = await ledger.sync(entity, edits, removed, True, set())

        assert _deleted(port) == [investment.id]
        [updated] = _saved(port)
        assert updated.id == investment.id
        assert updated.ref == investment.ref
        assert updated.amount == Dezimal(6000)
        assert updated.currency == "USD"
        assert updated.name == "Renamed"
        assert updated.date == datetime(2025, 1, 3, tzinfo=tzlocal())
        assert changes.updated == [investment.id]
        assert changes.created == []

    @pytest.mark.asyncio
    async def test_an_unchanged_investment_is_left_alone(self):
        entity = _entity()
        stored = _deposit(entry_id=uuid4())
        investment = _tx(entity, TxType.INVESTMENT, date(2025, 1, 1), "5000")
        ledger, port = _ledger([investment])
        edits, removed = ManualDepositLedger.pair_edits(
            _position(entity, [stored]),
            _position(entity, [_deposit(rate="0.03", entry_id=stored.id)]),
        )

        changes = await ledger.sync(entity, edits, removed, True, set())

        port.save.assert_not_awaited()
        port.delete_by_id.assert_not_awaited()
        assert changes.updated == []

    @pytest.mark.asyncio
    async def test_hand_entered_investment_of_another_deposit_is_not_touched(self):
        entity = _entity()
        edited_stored = _deposit(entry_id=uuid4())
        other_stored = _deposit(
            amount="2000", name="Other", creation=date(2025, 1, 1), entry_id=uuid4()
        )
        other_investment = _tx(
            entity,
            TxType.INVESTMENT,
            date(2025, 1, 1),
            "2000",
            ref="typed-by-hand",
            name="Other",
        )
        ledger, port = _ledger([other_investment])
        edits, removed = ManualDepositLedger.pair_edits(
            _position(entity, [edited_stored, other_stored]),
            _position(
                entity,
                [
                    _deposit(amount="2000", entry_id=edited_stored.id),
                    _deposit(
                        amount="2000",
                        name="Other",
                        creation=date(2025, 1, 1),
                        entry_id=other_stored.id,
                    ),
                ],
            ),
        )

        changes = await ledger.sync(entity, edits, removed, True, set())

        port.delete_by_id.assert_not_awaited()
        port.save.assert_not_awaited()
        assert changes.updated == []

    @pytest.mark.asyncio
    async def test_discarding_a_removed_deposit_deletes_its_transactions(self):
        entity = _entity()
        removed_deposit = _deposit(entry_id=uuid4())
        kept_deposit = _deposit(
            amount="2000", creation=date(2025, 2, 1), entry_id=uuid4()
        )
        investment = _tx(entity, TxType.INVESTMENT, date(2025, 1, 1), "5000")
        interest = _tx(entity, TxType.INTEREST, date(2025, 7, 1), "49.59")
        kept_investment = _tx(entity, TxType.INVESTMENT, date(2025, 2, 1), "2000")
        ledger, port = _ledger([investment, interest, kept_investment])
        edits, removed = ManualDepositLedger.pair_edits(
            _position(entity, [removed_deposit, kept_deposit]),
            _position(entity, [kept_deposit]),
        )

        changes = await ledger.sync(entity, edits, removed, True, {removed_deposit.id})

        assert set(_deleted(port)) == {investment.id, interest.id}
        assert set(changes.deleted) == {investment.id, interest.id}

    @pytest.mark.asyncio
    async def test_a_removed_deposit_keeps_its_transactions_unless_asked(self):
        entity = _entity()
        removed_deposit = _deposit(entry_id=uuid4())
        investment = _tx(entity, TxType.INVESTMENT, date(2025, 1, 1), "5000")
        ledger, port = _ledger([investment])
        edits, removed = ManualDepositLedger.pair_edits(
            _position(entity, [removed_deposit]), _position(entity, [])
        )

        changes = await ledger.sync(entity, edits, removed, True, set())

        port.delete_by_id.assert_not_awaited()
        assert changes.deleted == []

    @pytest.mark.asyncio
    async def test_corrects_the_history_of_an_edited_deposit(self):
        entity = _entity()
        stored = _deposit(entry_id=uuid4())
        edited = _deposit(amount="6000", entry_id=stored.id)
        position_port = AsyncMock()
        networth_port = AsyncMock()
        ledger, _ = _ledger([], position_port, networth_port)
        edits, removed = ManualDepositLedger.pair_edits(
            _position(entity, [stored]), _position(entity, [edited])
        )

        await ledger.sync(entity, edits, removed, True, set())

        position_port.correct_manual_deposit_history.assert_awaited_once_with(
            entity.id, stored, edited
        )
        networth_port.invalidate.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_renaming_does_not_rewrite_history(self):
        entity = _entity()
        stored = _deposit(entry_id=uuid4())
        position_port = AsyncMock()
        networth_port = AsyncMock()
        ledger, _ = _ledger([], position_port, networth_port)
        edits, removed = ManualDepositLedger.pair_edits(
            _position(entity, [stored]),
            _position(entity, [_deposit(name="New name", entry_id=stored.id)]),
        )

        await ledger.sync(entity, edits, removed, True, set())

        position_port.correct_manual_deposit_history.assert_not_awaited()
        networth_port.invalidate.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_twin_deposits_keep_their_history(self):
        entity = _entity()
        first = _deposit(entry_id=uuid4())
        twin = _deposit(entry_id=uuid4())
        position_port = AsyncMock()
        ledger, _ = _ledger([], position_port, AsyncMock())
        edits, removed = ManualDepositLedger.pair_edits(
            _position(entity, [first, twin]),
            _position(
                entity,
                [
                    _deposit(amount="6000", entry_id=first.id),
                    _deposit(entry_id=twin.id),
                ],
            ),
        )

        await ledger.sync(entity, edits, removed, True, set())

        position_port.correct_manual_deposit_history.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_a_deposit_added_by_mistake_leaves_the_history(self):
        entity = _entity()
        mistaken = _deposit(entry_id=uuid4())
        kept = _deposit(amount="2000", entry_id=uuid4())
        position_port = AsyncMock()
        networth_port = AsyncMock()
        ledger, _ = _ledger([], position_port, networth_port)
        edits, removed = ManualDepositLedger.pair_edits(
            _position(entity, [mistaken, kept]), _position(entity, [kept])
        )

        await ledger.sync(entity, edits, removed, True, set(), {mistaken.id})

        position_port.delete_manual_deposit_history.assert_awaited_once_with(
            entity.id, mistaken
        )
        networth_port.invalidate.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_a_removed_deposit_keeps_its_history_unless_mistaken(self):
        entity = _entity()
        removed_deposit = _deposit(entry_id=uuid4())
        position_port = AsyncMock()
        ledger, _ = _ledger([], position_port, AsyncMock())
        edits, removed = ManualDepositLedger.pair_edits(
            _position(entity, [removed_deposit]), _position(entity, [])
        )

        await ledger.sync(entity, edits, removed, True, {removed_deposit.id}, set())

        position_port.delete_manual_deposit_history.assert_not_awaited()


class TestLinkedTransactions:
    def test_payouts_follow_the_deposit_they_match(self):
        entity = _entity()
        short = _deposit(amount="1000", maturity=date(2025, 4, 1))
        long = _deposit(amount="3000", maturity=date(2025, 7, 1))
        transactions = [
            _tx(entity, TxType.INVESTMENT, date(2025, 1, 1), "1000"),
            _tx(entity, TxType.INVESTMENT, date(2025, 1, 1), "3000"),
            _tx(entity, TxType.REPAYMENT, date(2025, 4, 2), "1000"),
            _tx(entity, TxType.INTEREST, date(2025, 4, 2), "4.93"),
        ]

        linked = ManualDepositLedger.linked_transactions(
            short, [short, long], transactions
        )

        assert [(tx.type, tx.amount) for tx in linked] == [
            (TxType.INVESTMENT, Dezimal(1000)),
            (TxType.REPAYMENT, Dezimal(1000)),
            (TxType.INTEREST, Dezimal("4.93")),
        ]
