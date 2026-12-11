import sqlite3
from datetime import date, datetime
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
import pytest_asyncio
from dateutil.tz import tzlocal

import application.use_cases.manual_transaction_common as manual_transaction_common
import application.use_cases.settle_manual_deposit as settle_manual_deposit
import application.use_cases.update_position as update_position
from application.use_cases.get_gains_timeline import GetGainsTimelineImpl
from application.use_cases.get_manual_deposit_transactions import (
    GetManualDepositTransactionsImpl,
)
from application.use_cases.manual_deposit_common import ManualDepositLedger
from application.use_cases.manual_historic_common import (
    ManualHistoricWriter,
    load_manual_position,
)
from application.use_cases.manual_position_snapshot import (
    ManualPositionSnapshotWriter,
)
from application.use_cases.settle_manual_deposit import SettleManualDepositImpl
from application.use_cases.update_position import UpdatePositionImpl
from domain.data_init import DatasourceInitContext
from domain.dezimal import Dezimal
from domain.fetch_record import DataSource
from domain.gains_timeline import GainsAssetFilter, GainsQuality, GainsTimelineQuery
from domain.global_position import ProductType, UpdatePositionRequest
from domain.manual_deposit import (
    ManualDepositTransactionsRequest,
    SettleManualDepositRequest,
)
from domain.networth_timeline import NetworthTimelineState
from domain.transactions import TxType
from infrastructure.controller.mappers.manual_position_mapper import (
    map_manual_entry_options,
    map_manual_products,
)
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.transaction_handler import TransactionHandler
from infrastructure.repository.db.upgrader import DatabaseUpgrader
from infrastructure.repository.db.version_registry import versions
from infrastructure.repository.entity.entity_repository import EntitySQLRepository
from infrastructure.repository.gains_timeline.gains_timeline_repository import (
    GainsTimelineSQLRepository,
)
from infrastructure.repository.historic.historic_repository import (
    HistoricSQLRepository,
)
from infrastructure.repository.networth_timeline.networth_timeline_repository import (
    NetworthTimelineSQLRepository,
)
from infrastructure.repository.position.manual_position_data_repository import (
    ManualPositionDataSQLRepository,
)
from infrastructure.repository.position.position_repository import (
    PositionSQLRepository,
)
from infrastructure.repository.transaction.transaction_repository import (
    TransactionSQLRepository,
)
from infrastructure.repository.virtual.virtual_import_repository import (
    VirtualImportRepository,
)


def _deposit_payload(amount, entry_id=None):
    return {
        "DEPOSIT": {
            "entries": [
                {
                    "id": str(entry_id) if entry_id else None,
                    "name": "Term deposit",
                    "amount": amount,
                    "currency": "EUR",
                    "interest_rate": 0.02,
                    "creation": "2025-01-01",
                    "maturity": "2025-04-01",
                }
            ]
        }
    }


@pytest_asyncio.fixture
async def env(monkeypatch):
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    db = DBClient(connection)
    await DatabaseUpgrader(
        db, versions, DatasourceInitContext(config=AsyncMock())
    ).upgrade()
    entities = EntitySQLRepository(db)
    positions = PositionSQLRepository(db)
    transactions = TransactionSQLRepository(db)
    imports = VirtualImportRepository(db)
    networth = NetworthTimelineSQLRepository(db)
    handler = TransactionHandler(client=db)
    snapshot_writer = ManualPositionSnapshotWriter(
        position_port=positions,
        manual_position_data_port=ManualPositionDataSQLRepository(db),
        virtual_import_registry=imports,
        real_estate_port=AsyncMock(),
        loan_calculator=AsyncMock(),
    )
    ledger = ManualDepositLedger(
        transactions, imports, position_port=positions, networth_timeline_port=networth
    )
    exchange_rates = AsyncMock()
    exchange_rates.get.return_value = {}
    entity_port = AsyncMock()
    entity_port.get_disabled_entities.return_value = []
    metal = AsyncMock()
    metal.get_partial_historic_rates.return_value = None

    def at(moment: datetime):
        class Frozen(datetime):
            @classmethod
            def now(cls, tz=None):
                return moment.astimezone(tz) if tz else moment

        for module in (
            update_position,
            settle_manual_deposit,
            manual_transaction_common,
        ):
            monkeypatch.setattr(module, "datetime", Frozen)

    async def entry_id(entity_id: UUID) -> UUID:
        position = await load_manual_position(imports, positions, entity_id)
        return position.products[ProductType.DEPOSIT].entries[0].id

    yield type(
        "Env",
        (),
        dict(
            at=staticmethod(at),
            entry_id=staticmethod(entry_id),
            positions=positions,
            transactions=transactions,
            networth=networth,
            update=UpdatePositionImpl(
                entities,
                positions,
                AsyncMock(),
                AsyncMock(),
                handler,
                imports,
                snapshot_writer,
                ManualHistoricWriter(HistoricSQLRepository(db), transactions, imports),
                ledger,
            ),
            settle=SettleManualDepositImpl(
                entities,
                positions,
                transactions,
                imports,
                snapshot_writer,
                handler,
                ledger,
            ),
            linked=GetManualDepositTransactionsImpl(positions, imports, ledger),
            timeline=GetGainsTimelineImpl(
                GainsTimelineSQLRepository(db), exchange_rates, entity_port, metal
            ),
        ),
    )
    connection.close()


async def _manual_deposit_txs(env, entity_id):
    stored = await env.transactions.get_by_entity_and_source(
        entity_id, DataSource.MANUAL
    )
    return sorted(
        (
            (tx.type, tx.amount, tx.date.astimezone(tzlocal()).date())
            for tx in stored.investment
        ),
        key=lambda item: (item[2], item[0].value),
    )


class TestManualDepositFlow:
    @pytest.mark.asyncio
    async def test_create_edit_and_settle_late_reconcile_in_the_timeline(self, env):
        env.at(datetime(2025, 3, 1, 12, tzinfo=tzlocal()))
        created = await env.update.execute(
            UpdatePositionRequest(
                products=map_manual_products(_deposit_payload(5000)),
                new_entity_name="My bank",
                create_investment_txs=True,
            )
        )
        entity_id = created.entity_id
        [investment_id] = created.transactions.created
        await env.networth.persist(
            [], "EUR", NetworthTimelineState(inputs_signature="computed"), True
        )

        env.at(datetime(2025, 3, 10, 12, tzinfo=tzlocal()))
        edited = await env.update.execute(
            UpdatePositionRequest(
                products=map_manual_products(
                    _deposit_payload(6000, await env.entry_id(entity_id))
                ),
                entity_id=entity_id,
                create_investment_txs=True,
            )
        )
        linked = await env.linked.execute(
            ManualDepositTransactionsRequest(
                entity_id=entity_id, entry_id=await env.entry_id(entity_id)
            )
        )

        env.at(datetime(2025, 4, 5, 12, tzinfo=tzlocal()))
        settled = await env.settle.execute(
            SettleManualDepositRequest(
                entity_id=entity_id,
                entry_id=await env.entry_id(entity_id),
                payout_date=date(2025, 4, 3),
                interests=Dezimal("29.59"),
                retentions=Dezimal("5.62"),
                create_investment_tx=True,
            )
        )

        assert edited.transactions.updated == [investment_id]
        assert edited.transactions.created == []
        assert [tx.id for tx in linked] == [investment_id]
        assert len(settled.created) == 2
        assert (await env.networth.get_state()).inputs_signature != "computed"
        assert await _manual_deposit_txs(env, entity_id) == [
            (TxType.INVESTMENT, Dezimal(6000), date(2025, 1, 1)),
            (TxType.INTEREST, Dezimal("29.59"), date(2025, 4, 3)),
            (TxType.REPAYMENT, Dezimal(6000), date(2025, 4, 3)),
        ]
        assert (
            await load_manual_position(
                env.update._virtual_import_registry, env.positions, entity_id
            )
            is not None
        )

        result = await env.timeline.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.DEPOSIT)],
                entities=[entity_id],
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        assert result.points[0].date == date(2025, 1, 1)
        assert by_day[date(2025, 1, 1)].value == Dezimal(6000)
        assert by_day[date(2025, 1, 1)].net_contributions == Dezimal(6000)
        assert by_day[date(2025, 3, 9)].value == Dezimal(6000)
        assert by_day[date(2025, 3, 10)].value == Dezimal(6000)
        assert by_day[date(2025, 3, 10)].period_return == Dezimal(0)
        assert by_day[date(2025, 4, 4)].value == Dezimal(6000)
        assert by_day[date(2025, 4, 5)].value == Dezimal(0)
        assert by_day[date(2025, 4, 5)].net_contributions == Dezimal("-23.97")
        assert by_day[date(2025, 4, 5)].gain == Dezimal("23.97")
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_a_deposit_entered_by_mistake_takes_its_transactions_along(self, env):
        env.at(datetime(2025, 3, 1, 12, tzinfo=tzlocal()))
        created = await env.update.execute(
            UpdatePositionRequest(
                products=map_manual_products(_deposit_payload(5000)),
                new_entity_name="My bank",
                create_investment_txs=True,
            )
        )
        entity_id = created.entity_id

        env.at(datetime(2025, 3, 5, 12, tzinfo=tzlocal()))
        entry_id = await env.entry_id(entity_id)
        deleted = await env.update.execute(
            UpdatePositionRequest(
                products=map_manual_products({"DEPOSIT": {"entries": []}}),
                entity_id=entity_id,
                discard_transactions_of=[entry_id],
                entries_added_by_mistake=[entry_id],
            )
        )
        result = await env.timeline.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.DEPOSIT)],
                entities=[entity_id],
            )
        )

        assert deleted.transactions.deleted == created.transactions.created
        assert await _manual_deposit_txs(env, entity_id) == []
        assert result.points == []
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_each_new_deposit_keeps_its_own_transaction_choice(self, env):
        env.at(datetime(2025, 3, 1, 12, tzinfo=tzlocal()))
        payload = _deposit_payload(5000)
        recorded, declined = (
            dict(payload["DEPOSIT"]["entries"][0]),
            dict(payload["DEPOSIT"]["entries"][0]),
        )
        declined.update(
            name="Already recorded elsewhere",
            amount=3000,
            tx_options={"create_transactions": False},
        )
        recorded["tx_options"] = {"create_transactions": True}
        raw = {"DEPOSIT": {"entries": [recorded, declined]}}

        created = await env.update.execute(
            UpdatePositionRequest(
                products=map_manual_products(raw),
                new_entity_name="My bank",
                entry_options=map_manual_entry_options(raw),
            )
        )

        assert len(created.transactions.created) == 1
        assert await _manual_deposit_txs(env, created.entity_id) == [
            (TxType.INVESTMENT, Dezimal(5000), date(2025, 1, 1)),
        ]

    @pytest.mark.asyncio
    async def test_toggle_off_creates_no_transaction(self, env):
        env.at(datetime(2025, 3, 1, 12, tzinfo=tzlocal()))
        created = await env.update.execute(
            UpdatePositionRequest(
                products=map_manual_products(_deposit_payload(5000)),
                new_entity_name="My bank",
                create_investment_txs=False,
            )
        )

        assert created.transactions.created == []
        assert await _manual_deposit_txs(env, created.entity_id) == []
        position = await load_manual_position(
            env.update._virtual_import_registry, env.positions, created.entity_id
        )
        [deposit] = position.products[ProductType.DEPOSIT].entries
        assert deposit.expected_interests == Dezimal("24.66")
