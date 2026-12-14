from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from dateutil.tz import tzlocal

from application.use_cases.manual_deposit_common import ManualDepositLedger
from application.use_cases.settle_manual_deposit import SettleManualDepositImpl
from domain.dezimal import Dezimal
from domain.entity import Entity, EntityOrigin, EntityType, Feature
from domain.exception.exceptions import (
    EntityNotFound,
    InvalidDepositSettlement,
    ManualInvestmentNotFound,
)
from domain.fetch_record import DataSource
from domain.global_position import Deposit, Deposits, GlobalPosition, ProductType
from domain.manual_deposit import SettleManualDepositRequest
from domain.transactions import DepositTx, Transactions, TxType
from domain.virtual_data import VirtualDataImport, VirtualDataSource


class _NoopTransaction:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *args):
        return False


def _entity():
    return Entity(
        id=uuid4(),
        name="Bank",
        natural_id=None,
        type=EntityType.FINANCIAL_INSTITUTION,
        origin=EntityOrigin.MANUAL,
        icon_url=None,
    )


def _deposit(entry_id, name="Term deposit", amount="5000"):
    return Deposit(
        id=entry_id,
        name=name,
        amount=Dezimal(amount),
        currency="EUR",
        interest_rate=Dezimal("0.02"),
        creation=datetime(2025, 1, 1),
        maturity=date(2025, 4, 1),
        source=DataSource.MANUAL,
    )


def _build(entity, deposits, transactions=()):
    position = GlobalPosition(
        id=uuid4(),
        entity=entity,
        products={ProductType.DEPOSIT: Deposits(list(deposits))},
    )
    entity_port = AsyncMock()
    entity_port.get_by_id.return_value = entity
    position_port = AsyncMock()
    position_port.get_by_id.return_value = position
    registry = AsyncMock()
    registry.get_last_import_records.return_value = [
        VirtualDataImport(
            import_id=uuid4(),
            global_position_id=position.id,
            source=VirtualDataSource.MANUAL,
            date=datetime(2025, 1, 2, tzinfo=tzlocal()),
            feature=Feature.POSITION,
            entity_id=entity.id,
        )
    ]
    transaction_port = AsyncMock()
    transaction_port.get_by_entity_and_source.return_value = Transactions(
        investment=list(transactions), account=[]
    )
    snapshot_writer = AsyncMock()
    handler = MagicMock()
    handler.start = MagicMock(return_value=_NoopTransaction())
    use_case = SettleManualDepositImpl(
        entity_port,
        position_port,
        transaction_port,
        registry,
        snapshot_writer,
        handler,
        ManualDepositLedger(transaction_port, registry),
    )
    return use_case, transaction_port, snapshot_writer


def _request(entity, entry_id, **kwargs):
    values = dict(
        entity_id=entity.id,
        entry_id=entry_id,
        payout_date=date(2025, 4, 3),
        interests=Dezimal("24.66"),
        retentions=Dezimal("4.68"),
        create_investment_tx=True,
    )
    values.update(kwargs)
    return SettleManualDepositRequest(**values)


def _saved(transaction_port) -> list[DepositTx]:
    return transaction_port.save.await_args.args[0].investment


class TestSettleManualDeposit:
    @pytest.mark.asyncio
    async def test_books_principal_and_interest_on_the_payout_day(self):
        entity = _entity()
        entry_id = uuid4()
        kept = _deposit(uuid4(), name="Other")
        investment = ManualDepositLedger.deposit_tx(
            entity,
            _deposit(entry_id),
            TxType.INVESTMENT,
            Dezimal(5000),
            datetime(2025, 1, 1, tzinfo=tzlocal()),
        )
        use_case, transaction_port, snapshot_writer = _build(
            entity, [_deposit(entry_id), kept], [investment]
        )

        changes = await use_case.execute(_request(entity, entry_id))

        repayment, interest = _saved(transaction_port)
        payout = datetime(2025, 4, 3, tzinfo=tzlocal())
        assert (repayment.type, repayment.amount, repayment.date) == (
            TxType.REPAYMENT,
            Dezimal(5000),
            payout,
        )
        assert (interest.type, interest.amount, interest.retentions) == (
            TxType.INTEREST,
            Dezimal("24.66"),
            Dezimal("4.68"),
        )
        assert interest.net_amount == Dezimal("19.98")
        assert interest.date == payout
        assert changes.created == [repayment.id, interest.id]
        written_entity, written = snapshot_writer.write.await_args.args
        assert written_entity is entity
        assert [d.name for d in written.products[ProductType.DEPOSIT].entries] == [
            "Other"
        ]
        assert written.source == DataSource.MANUAL

    @pytest.mark.asyncio
    async def test_records_the_missing_investment_when_asked(self):
        entity = _entity()
        entry_id = uuid4()
        use_case, transaction_port, _ = _build(entity, [_deposit(entry_id)])

        await use_case.execute(_request(entity, entry_id))

        investment = _saved(transaction_port)[0]
        assert investment.type == TxType.INVESTMENT
        assert investment.amount == Dezimal(5000)
        assert investment.date == datetime(2025, 1, 1, tzinfo=tzlocal())

    @pytest.mark.asyncio
    async def test_without_interest_only_the_principal_comes_back(self):
        entity = _entity()
        entry_id = uuid4()
        use_case, transaction_port, _ = _build(entity, [_deposit(entry_id)])

        await use_case.execute(
            _request(
                entity,
                entry_id,
                interests=Dezimal(0),
                retentions=Dezimal(0),
                create_investment_tx=False,
            )
        )

        assert [tx.type for tx in _saved(transaction_port)] == [TxType.REPAYMENT]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "overrides, reason",
        [
            ({"payout_date": date(2024, 12, 31)}, "PAYOUT_BEFORE_CREATION"),
            (
                {"payout_date": date.today() + timedelta(days=1)},
                "PAYOUT_IN_FUTURE",
            ),
            ({"interests": Dezimal(-1)}, "NEGATIVE_AMOUNT"),
            (
                {"interests": Dezimal(10), "retentions": Dezimal(11)},
                "RETENTIONS_ABOVE_INTEREST",
            ),
        ],
    )
    async def test_rejects_inconsistent_settlements(self, overrides, reason):
        entity = _entity()
        entry_id = uuid4()
        use_case, transaction_port, snapshot_writer = _build(
            entity, [_deposit(entry_id)]
        )

        with pytest.raises(InvalidDepositSettlement) as error:
            await use_case.execute(_request(entity, entry_id, **overrides))

        assert error.value.reason == reason
        transaction_port.save.assert_not_awaited()
        snapshot_writer.write.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_unknown_deposit_or_entity(self):
        entity = _entity()
        use_case, _, _ = _build(entity, [_deposit(uuid4())])

        with pytest.raises(ManualInvestmentNotFound):
            await use_case.execute(_request(entity, uuid4()))

        use_case._entity_port.get_by_id.return_value = None
        with pytest.raises(EntityNotFound):
            await use_case.execute(_request(entity, uuid4()))
