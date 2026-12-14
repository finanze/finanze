import sqlite3
from datetime import date, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio
from dateutil.tz import tzlocal

from application.use_cases.get_gains_timeline import GetGainsTimelineImpl
from application.use_cases.manual_historic_common import ManualHistoricWriter
from application.use_cases.manual_position_snapshot import (
    ManualPositionSnapshotWriter,
)
from domain.data_init import DatasourceInitContext
from domain.dezimal import Dezimal
from domain.entity import Entity, EntityOrigin, EntityType
from domain.fetch_record import DataSource
from domain.gains_timeline import (
    GainsAssetFilter,
    GainsQuality,
    GainsTimelineQuery,
    GainsWarning,
)
from domain.global_position import (
    Deposit,
    Deposits,
    EquityType,
    FactoringDetail,
    FactoringInvestments,
    GlobalPosition,
    ProductType,
    StockDetail,
    StockInvestments,
)
from domain.transactions import DepositTx, StockTx, Transactions, TxType
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.upgrader import DatabaseUpgrader
from infrastructure.repository.db.version_registry import versions
from infrastructure.repository.entity.entity_repository import EntitySQLRepository
from infrastructure.repository.gains_timeline.gains_timeline_repository import (
    GainsTimelineSQLRepository,
)
from infrastructure.repository.historic.historic_repository import (
    HistoricSQLRepository,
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

_ISIN = "IE00B4L5Y983"


def _local(day: date, hour: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=tzlocal())


def _entity(name: str) -> Entity:
    return Entity(
        id=uuid4(),
        name=name,
        natural_id=None,
        type=EntityType.FINANCIAL_INSTITUTION,
        origin=EntityOrigin.MANUAL,
        icon_url=None,
    )


def _stock(shares: str, market_value: str, initial_investment: str) -> StockDetail:
    return StockDetail(
        id=uuid4(),
        name="World ETF",
        ticker="IWDA",
        isin=_ISIN,
        shares=Dezimal(shares),
        market_value=Dezimal(market_value),
        currency="EUR",
        type=EquityType.ETF,
        initial_investment=Dezimal(initial_investment),
        source=DataSource.MANUAL,
    )


@pytest_asyncio.fixture
async def env():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    db = DBClient(connection)
    await DatabaseUpgrader(
        db, versions, DatasourceInitContext(config=AsyncMock())
    ).upgrade()
    positions = PositionSQLRepository(db)
    transactions = TransactionSQLRepository(db)
    imports = VirtualImportRepository(db)
    snapshot_writer = ManualPositionSnapshotWriter(
        position_port=positions,
        manual_position_data_port=ManualPositionDataSQLRepository(db),
        virtual_import_registry=imports,
        real_estate_port=AsyncMock(),
        loan_calculator=AsyncMock(),
    )
    historic_writer = ManualHistoricWriter(
        HistoricSQLRepository(db), transactions, imports
    )
    exchange_rates = AsyncMock()
    exchange_rates.get.return_value = {}
    entity_port = AsyncMock()
    entity_port.get_disabled_entities.return_value = []
    metal = AsyncMock()
    metal.get_partial_historic_rates.return_value = None
    timeline = GetGainsTimelineImpl(
        GainsTimelineSQLRepository(db), exchange_rates, entity_port, metal
    )
    yield (
        EntitySQLRepository(db),
        transactions,
        snapshot_writer,
        historic_writer,
        timeline,
    )
    connection.close()


class TestManualPositionTimelineFlow:
    @pytest.mark.asyncio
    async def test_hand_entered_positions_reconcile_with_their_transactions(self, env):
        entities, transactions, snapshot_writer, historic_writer, timeline = env
        manual = _entity("My broker")
        other = _entity("Other broker")
        await entities.insert(manual)
        await entities.insert(other)

        await transactions.save(
            Transactions(
                investment=[
                    StockTx(
                        id=uuid4(),
                        ref=f"manual-{uuid4().hex}",
                        name="World ETF",
                        amount=Dezimal(1000),
                        currency="EUR",
                        type=TxType.BUY,
                        date=_local(date(2025, 2, 1), 10),
                        entity=manual,
                        source=DataSource.MANUAL,
                        product_type=ProductType.STOCK_ETF,
                        shares=Dezimal(10),
                        price=Dezimal(100),
                        fees=Dezimal(0),
                        net_amount=Dezimal(1000),
                        isin=_ISIN,
                        ticker="IWDA",
                        equity_type=EquityType.ETF,
                    ),
                    DepositTx(
                        id=uuid4(),
                        ref=f"manual-{uuid4().hex}",
                        name="Term deposit",
                        amount=Dezimal(2000),
                        currency="EUR",
                        type=TxType.INVESTMENT,
                        date=_local(date(2025, 2, 15)),
                        entity=manual,
                        source=DataSource.MANUAL,
                        product_type=ProductType.DEPOSIT,
                        fees=Dezimal(0),
                        retentions=Dezimal(0),
                        net_amount=Dezimal(2000),
                    ),
                ]
            )
        )
        factoring = FactoringDetail(
            id=uuid4(),
            name="Invoice 42",
            amount=Dezimal(500),
            currency="EUR",
            interest_rate=Dezimal("0.1"),
            start=_local(date(2025, 2, 10)),
            maturity=date(2025, 4, 10),
            type="SIMPLE",
            state="OUTSTANDING",
            source=DataSource.MANUAL,
        )
        added = GlobalPosition(
            id=uuid4(),
            entity=manual,
            date=_local(date(2025, 3, 1), 12),
            products={
                ProductType.STOCK_ETF: StockInvestments([_stock("10", "1200", "1000")]),
                ProductType.FACTORING: FactoringInvestments([factoring]),
                ProductType.DEPOSIT: Deposits(
                    [
                        Deposit(
                            id=uuid4(),
                            name="Term deposit",
                            amount=Dezimal(2000),
                            currency="EUR",
                            interest_rate=Dezimal("0.02"),
                            creation=_local(date(2025, 2, 15)),
                            maturity=date(2025, 5, 15),
                            source=DataSource.MANUAL,
                        )
                    ]
                ),
            },
            source=DataSource.MANUAL,
        )
        await snapshot_writer.write(manual, added)
        await historic_writer.sync_position(manual, added)
        await snapshot_writer.write(
            other,
            GlobalPosition(
                id=uuid4(),
                entity=other,
                date=_local(date(2025, 3, 10), 12),
                products={
                    ProductType.STOCK_ETF: StockInvestments([_stock("5", "650", "500")])
                },
                source=DataSource.MANUAL,
            ),
        )

        result = await timeline.execute(
            GainsTimelineQuery(
                assets=[
                    GainsAssetFilter(product_type=ProductType.STOCK_ETF),
                    GainsAssetFilter(product_type=ProductType.FACTORING),
                    GainsAssetFilter(product_type=ProductType.DEPOSIT),
                ],
                entities=[manual.id, other.id],
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        assert result.points[0].date == date(2025, 2, 1)
        assert by_day[date(2025, 2, 10)].value == Dezimal(1500)
        assert by_day[date(2025, 2, 15)].value == Dezimal(3500)
        assert by_day[date(2025, 2, 28)].net_contributions == Dezimal(3500)
        assert by_day[date(2025, 3, 1)].value == Dezimal(3700)
        assert by_day[date(2025, 3, 1)].net_contributions == Dezimal(3500)
        assert by_day[date(2025, 3, 10)].value == Dezimal(4350)
        assert by_day[date(2025, 3, 10)].net_contributions == Dezimal(4000)
        assert by_day[date(2025, 3, 10)].period_return == Dezimal(0)
        assert result.points[-1].date == date(2025, 3, 10)
        assert result.quality != GainsQuality.DEGRADED
        assert GainsWarning.ORPHAN_SELLS not in result.warnings
