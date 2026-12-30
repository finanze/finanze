"""Hand-kept stocks, ETFs and funds through the real use cases, on a migrated
database: the transactions their saves create, the lots they explain and how
the gains timeline reconciles them."""

import sqlite3
from dataclasses import replace
from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from dateutil.tz import tzlocal

import application.use_cases.manual_holdings_common as manual_holdings_common
import application.use_cases.manual_transaction_common as manual_transaction_common
import application.use_cases.update_position as update_position
from application.use_cases.add_manual_transaction import AddManualTransactionImpl
from application.use_cases.complete_manual_history import CompleteManualHistoryImpl
from application.use_cases.delete_manual_transaction import (
    DeleteManualTransactionImpl,
)
from application.use_cases.get_gains_timeline import GetGainsTimelineImpl
from application.use_cases.get_manual_holding_lots import GetManualHoldingLotsImpl
from application.use_cases.get_manual_holding_transactions import (
    GetManualHoldingTransactionsImpl,
)
from application.use_cases.manual_deposit_common import ManualDepositLedger
from application.use_cases.manual_historic_common import (
    ManualHistoricWriter,
    load_manual_position,
)
from application.use_cases.manual_holdings_common import ManualHoldingLedger
from application.use_cases.manual_position_snapshot import (
    ManualPositionSnapshotWriter,
)
from application.use_cases.trade_manual_position import TradeManualPositionImpl
from application.use_cases.update_manual_transaction import (
    UpdateManualTransactionImpl,
)
from application.use_cases.update_position import UpdatePositionImpl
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
from domain.global_position import ProductType, UpdatePositionRequest
from domain.manual_entry_options import ManualPurchase
from domain.manual_holdings import (
    CompleteManualHistoryRequest,
    InvalidManualTrade,
    InvalidManualTradeReason,
    ManualHoldingRequest,
    TradeManualPositionRequest,
)
from domain.transactions import (
    AddManualTransactionRequest,
    HoldingTransactionsFilter,
    TransactionQueryRequest,
    TxType,
    UpdateManualTransactionRequest,
)
from infrastructure.controller.mappers.manual_position_mapper import (
    map_manual_entry_options,
    map_manual_products,
)
from infrastructure.controller.mappers.transaction_mapper import (
    map_manual_transaction,
)
from infrastructure.repository.crypto.crypto_asset_repository import (
    CryptoAssetRegistryRepository,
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
from infrastructure.repository.instrument_history.instrument_price_history_repository import (
    InstrumentPriceHistorySQLRepository,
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

D = Dezimal
ISIN = "IE00MANUAL01"


def _stock(
    shares,
    cost,
    market_value,
    entry_id=None,
    tx_options=None,
    name="Manual ETF",
    isin=ISIN,
):
    entry = {
        "id": str(entry_id) if entry_id else None,
        "name": name,
        "ticker": "",
        "isin": isin,
        "shares": shares,
        "initial_investment": cost,
        "market_value": market_value,
        "currency": "EUR",
        "type": "ETF",
        "manual_data": {"tracker_key": None},
    }
    if tx_options is not None:
        entry["tx_options"] = tx_options
    return entry


def _fund(shares, cost, market_value, entry_id=None, tx_options=None, portfolio=None):
    entry = {
        "id": str(entry_id) if entry_id else None,
        "name": "Manual Fund",
        "isin": "LU0000FUND01",
        "market": "",
        "shares": shares,
        "initial_investment": cost,
        "market_value": market_value,
        "currency": "EUR",
        "type": "MUTUAL_FUND",
        "portfolio": portfolio,
        "manual_data": {"tracker_key": None},
    }
    if tx_options is not None:
        entry["tx_options"] = tx_options
    return entry


def _purchase(day, shares, price, fees=0):
    return {"date": day, "shares": shares, "price": price, "fees": fees}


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
    gains = GainsTimelineSQLRepository(db)
    handler = TransactionHandler(client=db)
    snapshot_writer = ManualPositionSnapshotWriter(
        position_port=positions,
        manual_position_data_port=ManualPositionDataSQLRepository(db),
        virtual_import_registry=imports,
        real_estate_port=AsyncMock(),
        loan_calculator=AsyncMock(),
    )
    prices = InstrumentPriceHistorySQLRepository(db)
    holdings = ManualHoldingLedger(
        transactions, gains, imports, positions, prices, networth_timeline_port=networth
    )
    crypto_assets = CryptoAssetRegistryRepository(db)
    crypto_info = AsyncMock()
    update = UpdatePositionImpl(
        entities,
        positions,
        crypto_assets,
        crypto_info,
        handler,
        imports,
        snapshot_writer,
        ManualHistoricWriter(HistoricSQLRepository(db), transactions, imports),
        ManualDepositLedger(transactions, imports, position_port=positions),
        holdings,
    )
    labeler = AsyncMock()
    exchange_rates = AsyncMock()
    rates = {}
    exchange_rates.get.return_value = rates
    entity_port = AsyncMock()
    entity_port.get_disabled_entities.return_value = []
    metal = AsyncMock()
    metal.get_price_history.return_value = None

    def at(day: str):
        moment = datetime.fromisoformat(f"{day}T12:00:00").replace(tzinfo=tzlocal())

        class Frozen(datetime):
            @classmethod
            def now(cls, tz=None):
                return moment.astimezone(tz) if tz else moment

        for module in (
            update_position,
            manual_transaction_common,
            manual_holdings_common,
        ):
            monkeypatch.setattr(module, "datetime", Frozen)

    async def entry(entity_id: UUID, product_type=ProductType.STOCK_ETF):
        position = await load_manual_position(imports, positions, entity_id)
        container = position.products.get(product_type)
        entries = container.entries if container else []
        return entries[0] if entries else None

    async def save(products, entity_id=None, **extra):
        return await update.execute(
            UpdatePositionRequest(
                products=map_manual_products(products),
                entry_options=map_manual_entry_options(products),
                entity_id=entity_id,
                new_entity_name=None if entity_id else "My broker",
                **extra,
            )
        )

    async def manual_txs(entity_id):
        stored = await transactions.get_by_entity_and_source(
            entity_id, DataSource.MANUAL
        )
        return sorted(
            (
                (
                    tx.type,
                    tx.date.astimezone(tzlocal()).date(),
                    tx.shares,
                    tx.amount,
                )
                for tx in stored.investment
            ),
            key=lambda item: (item[1], item[0].value),
        )

    async def timeline(entity_id, product_type=ProductType.STOCK_ETF, **query):
        return await GetGainsTimelineImpl(
            gains, exchange_rates, entity_port, metal
        ).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=product_type)],
                entities=[entity_id],
                **query,
            )
        )

    yield type(
        "Env",
        (),
        dict(
            at=staticmethod(at),
            entry=staticmethod(entry),
            save=staticmethod(save),
            manual_txs=staticmethod(manual_txs),
            timeline=staticmethod(timeline),
            db=db,
            handler=handler,
            labeler=labeler,
            holdings=holdings,
            entities=entities,
            positions=positions,
            crypto_assets=crypto_assets,
            crypto_info=crypto_info,
            rates=rates,
            networth=networth,
            prices=prices,
            snapshot_writer=snapshot_writer,
            transactions=transactions,
            imports=imports,
            update=update,
            trade=TradeManualPositionImpl(holdings, update, handler),
            lots=GetManualHoldingLotsImpl(holdings),
            history=CompleteManualHistoryImpl(holdings, update, handler),
            summary=GetManualHoldingTransactionsImpl(
                transactions, imports, positions, holdings
            ),
            add_tx=AddManualTransactionImpl(
                entities,
                transactions,
                imports,
                handler,
                HistoricSQLRepository(db),
                AsyncMock(),
                AsyncMock(),
                labeler,
                AsyncMock(),
                holdings,
                update,
            ),
            update_tx=UpdateManualTransactionImpl(
                entities,
                transactions,
                imports,
                handler,
                AsyncMock(),
                AsyncMock(),
                labeler,
                holdings,
                update,
            ),
            delete_tx=DeleteManualTransactionImpl(
                transactions, imports, handler, holdings, update
            ),
        ),
    )
    connection.close()


def _by_day(result):
    return {point.date: point.metrics for point in result.points}


def _trade(entity_id, entry, kind, day, shares, price, fees="0", preview=False):
    return TradeManualPositionRequest(
        entity_id=entity_id,
        product_type=ProductType.STOCK_ETF,
        entry_id=entry.id,
        kind=kind,
        date=date.fromisoformat(day),
        shares=D(shares),
        price=D(price),
        fees=D(fees),
        preview=preview,
    )


def _reconciled(result):
    assert result.quality != GainsQuality.DEGRADED
    assert GainsWarning.UNRECONCILED_FLOWS not in result.warnings
    assert GainsWarning.ORPHAN_SELLS not in result.warnings


class TestAddingAHolding:
    @pytest.mark.asyncio
    async def test_with_a_purchase_date_buys_every_share_that_day(self, env):
        env.at("2025-03-01")
        created = await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "100",
                        "5000",
                        "5200",
                        tx_options={"purchases": [_purchase("2025-02-10", 100, 50)]},
                    )
                ]
            }
        )

        entity_id = created.entity_id
        assert len(created.transactions.created) == 1
        assert await env.manual_txs(entity_id) == [
            (TxType.BUY, date(2025, 2, 10), D(100), D(5000))
        ]
        result = await env.timeline(entity_id)
        by_day = _by_day(result)
        assert result.points[0].date == date(2025, 2, 10)
        assert by_day[date(2025, 2, 10)].net_contributions == D(5000)
        assert by_day[date(2025, 3, 1)].value == D(5200)
        assert by_day[date(2025, 3, 1)].gain == D(200)
        _reconciled(result)

    @pytest.mark.asyncio
    async def test_without_a_date_records_nothing(self, env):
        env.at("2025-03-01")
        created = await env.save({"STOCK_ETF": [_stock("100", "5000", "5200")]})

        assert created.transactions.created == []
        result = await env.timeline(created.entity_id)
        assert result.points[0].date == date(2025, 3, 1)

    @pytest.mark.asyncio
    async def test_with_two_lots_one_of_them_today(self, env):
        env.at("2025-03-01")
        created = await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "120",
                        "5600",
                        "6000",
                        tx_options={
                            "purchases": [
                                _purchase("2025-02-10", 80, 45),
                                _purchase("2025-03-01", 40, 50),
                            ]
                        },
                    )
                ]
            }
        )

        entity_id = created.entity_id
        assert len(created.transactions.created) == 2
        result = await env.timeline(entity_id)
        by_day = _by_day(result)
        assert by_day[date(2025, 2, 10)].net_contributions == D(3600)
        assert by_day[date(2025, 3, 1)].net_contributions == D(5600)
        assert by_day[date(2025, 3, 1)].gain == D(400)
        _reconciled(result)

    @pytest.mark.asyncio
    async def test_partly_explained_by_its_purchases(self, env):
        env.at("2025-03-01")
        created = await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "120",
                        "6000",
                        "6000",
                        tx_options={"purchases": [_purchase("2025-02-10", 80, 45)]},
                    )
                ]
            }
        )

        entity_id = created.entity_id
        entry = await env.entry(entity_id)
        lots = await env.lots.execute(
            ManualHoldingRequest(entity_id, ProductType.STOCK_ETF, entry.id)
        )
        assert lots.explained_shares == D(80)
        assert lots.unexplained_shares == D(40)
        assert lots.unexplained_unit_cost == D(60)
        result = await env.timeline(entity_id)
        by_day = _by_day(result)
        assert by_day[date(2025, 3, 1)].net_contributions == D(6000)
        assert by_day[date(2025, 3, 1)].value == D(6000)
        _reconciled(result)

    @pytest.mark.asyncio
    async def test_purchases_cannot_exceed_the_shares_added(self, env):
        env.at("2025-03-01")
        with pytest.raises(InvalidManualTrade) as error:
            await env.save(
                {
                    "STOCK_ETF": [
                        _stock(
                            "50",
                            "2500",
                            "2500",
                            tx_options={"purchases": [_purchase("2025-02-10", 80, 45)]},
                        )
                    ]
                }
            )
        assert error.value.reason == InvalidManualTradeReason.PURCHASES_EXCEED_SHARES

    @pytest.mark.asyncio
    async def test_each_holding_keeps_its_own_choice(self, env):
        env.at("2025-03-01")
        created = await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "10",
                        "500",
                        "500",
                        tx_options={
                            "create_transactions": False,
                            "purchases": [_purchase("2025-02-10", 10, 50)],
                        },
                    ),
                    _stock(
                        "5",
                        "500",
                        "500",
                        name="Other",
                        isin="IE00OTHER001",
                        tx_options={"purchases": [_purchase("2025-02-11", 5, 100)]},
                    ),
                ]
            }
        )

        assert await env.manual_txs(created.entity_id) == [
            (TxType.BUY, date(2025, 2, 11), D(5), D(500))
        ]


async def _holding(env, shares="100", cost="5000", value="5000", day="2025-03-01"):
    env.at(day)
    created = await env.save({"STOCK_ETF": [_stock(shares, cost, value)]})
    return created.entity_id


class TestBuyingAndSelling:
    @pytest.mark.asyncio
    async def test_buying_more_matches_its_preview(self, env):
        entity_id = await _holding(env)
        env.at("2025-03-10")
        entry = await env.entry(entity_id)

        preview = await env.trade.execute(
            _trade(entity_id, entry, TxType.BUY, "2025-03-10", "20", "55", "5", True)
        )
        stored = await env.trade.execute(
            _trade(entity_id, entry, TxType.BUY, "2025-03-10", "20", "55", "5")
        )

        assert preview.shares == stored.shares == D(120)
        assert preview.initial_investment == stored.initial_investment == D(6105)
        assert preview.market_value == stored.market_value == D(6600)
        holding = await env.entry(entity_id)
        assert holding.id == stored.entry_id
        assert holding.shares == D(120)
        assert holding.initial_investment == D(6105)
        assert holding.market_value == D(6600)
        assert await env.manual_txs(entity_id) == [
            (TxType.BUY, date(2025, 3, 10), D(20), D(1100))
        ]
        result = await env.timeline(entity_id)
        by_day = _by_day(result)
        assert by_day[date(2025, 3, 10)].net_contributions == D(6105)
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_a_partial_sale_follows_fifo(self, env):
        env.at("2025-03-01")
        created = await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "120",
                        "6000",
                        "6000",
                        tx_options={"purchases": [_purchase("2025-02-10", 80, 45)]},
                    )
                ]
            }
        )
        entity_id = created.entity_id
        env.at("2025-03-20")
        entry = await env.entry(entity_id)

        preview = await env.trade.execute(
            _trade(entity_id, entry, TxType.SELL, "2025-03-20", "60", "55", "5", True)
        )
        stored = await env.trade.execute(
            _trade(entity_id, entry, TxType.SELL, "2025-03-20", "60", "55", "5")
        )

        # 40 shares without history at 60 go first, then 20 bought at 45
        assert stored.cost_sold == preview.cost_sold == D(3300)
        assert stored.proceeds == D(3295)
        assert stored.realized_gain == preview.realized_gain == D(-5)
        assert stored.initial_investment == D(2700)
        assert stored.shares == D(60)
        assert stored.market_value == D(3300)
        holding = await env.entry(entity_id)
        assert holding.initial_investment == D(2700)
        result = await env.timeline(entity_id)
        by_day = _by_day(result)
        assert by_day[date(2025, 3, 20)].value == D(3300)
        assert by_day[date(2025, 3, 20)].net_contributions == D(6000) - D(3295)
        _reconciled(result)

    @pytest.mark.asyncio
    async def test_selling_everything_closes_the_holding(self, env):
        entity_id = await _holding(env)
        env.at("2025-03-15")
        entry = await env.entry(entity_id)

        stored = await env.trade.execute(
            _trade(entity_id, entry, TxType.SELL, "2025-03-15", "100", "60")
        )

        assert stored.closes_position
        assert stored.entry_id is None
        assert stored.realized_gain == D(1000)
        assert await env.entry(entity_id) is None
        result = await env.timeline(entity_id)
        by_day = _by_day(result)
        assert by_day[date(2025, 3, 15)].value == D(0)
        assert by_day[date(2025, 3, 15)].gain == D(1000)
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_a_trade_dated_on_the_first_save_is_refused(self, env):
        entity_id = await _holding(env)
        env.at("2025-03-10")
        entry = await env.entry(entity_id)

        with pytest.raises(InvalidManualTrade) as error:
            await env.trade.execute(
                _trade(entity_id, entry, TxType.BUY, "2025-03-01", "10", "50")
            )
        assert error.value.reason == InvalidManualTradeReason.BEFORE_FIRST_RECORD
        assert error.value.day == date(2025, 3, 1)

    @pytest.mark.asyncio
    async def test_a_sale_dated_last_week_is_booked_on_its_day(self, env):
        entity_id = await _holding(env)
        env.at("2025-03-20")
        entry = await env.entry(entity_id)

        await env.trade.execute(
            _trade(entity_id, entry, TxType.SELL, "2025-03-12", "30", "55")
        )

        result = await env.timeline(entity_id)
        by_day = _by_day(result)
        assert by_day[date(2025, 3, 11)].value == D(5000)
        assert by_day[date(2025, 3, 12)].value == D(70) * D(55)
        assert by_day[date(2025, 3, 12)].net_contributions == D(5000) - D(1650)
        assert by_day[date(2025, 3, 20)].net_contributions == D(5000) - D(1650)
        _reconciled(result)
        bounded = await env.timeline(entity_id, from_date=date(2025, 3, 15))
        assert (
            bounded.points[-1].metrics.gain
            == by_day[bounded.points[-1].date].gain - by_day[date(2025, 3, 15)].gain
        )
        _reconciled(bounded)


class TestRememberedTrades:
    @pytest.mark.asyncio
    async def test_an_older_purchase_recorded_after_a_later_one(self, env):
        entity_id = await _holding(env)
        env.at("2025-03-20")
        entry = await env.entry(entity_id)
        await env.trade.execute(
            _trade(entity_id, entry, TxType.BUY, "2025-03-19", "20", "55")
        )
        env.at("2025-03-21")
        entry = await env.entry(entity_id)

        stored = await env.trade.execute(
            _trade(entity_id, entry, TxType.BUY, "2025-03-14", "10", "52")
        )

        assert stored.shares == D(130)
        result = await env.timeline(entity_id)
        by_day = _by_day(result)
        assert by_day[date(2025, 3, 20)].net_contributions == D(6100)
        assert by_day[date(2025, 3, 21)].net_contributions == D(6620)
        assert result.quality == GainsQuality.COMPLETE
        bounded = await env.timeline(entity_id, from_date=date(2025, 3, 15))
        assert bounded.quality == GainsQuality.COMPLETE
        assert (
            bounded.points[-1].metrics.net_contributions
            == by_day[bounded.points[-1].date].net_contributions
            - by_day[date(2025, 3, 15)].net_contributions
        )

    @pytest.mark.asyncio
    async def test_a_trade_on_the_first_save_says_where_older_ones_go(self, env):
        entity_id = await _holding(env)
        env.at("2025-03-21")
        entry = await env.entry(entity_id)

        with pytest.raises(InvalidManualTrade) as error:
            await env.trade.execute(
                _trade(entity_id, entry, TxType.BUY, "2025-02-20", "10", "52")
            )

        assert error.value.reason == InvalidManualTradeReason.BEFORE_FIRST_RECORD
        assert error.value.day == date(2025, 3, 1)


class TestEditingTheShareCount:
    @pytest.mark.asyncio
    async def test_a_correction_records_nothing(self, env):
        entity_id = await _holding(env)
        env.at("2025-03-10")
        entry = await env.entry(entity_id)

        saved = await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "110",
                        "5500",
                        "5500",
                        entry_id=entry.id,
                        tx_options={"share_change": {"kind": "CORRECTION"}},
                    )
                ]
            },
            entity_id=entity_id,
        )

        assert saved.transactions.created == []
        assert await env.manual_txs(entity_id) == []

    @pytest.mark.asyncio
    async def test_a_trade_records_the_difference(self, env):
        entity_id = await _holding(env)
        env.at("2025-03-10")
        entry = await env.entry(entity_id)

        saved = await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "80",
                        "4000",
                        "4400",
                        entry_id=entry.id,
                        tx_options={
                            "share_change": {
                                "kind": "TRADE",
                                "date": "2025-03-10",
                                "price": "55",
                            }
                        },
                    )
                ]
            },
            entity_id=entity_id,
        )

        assert len(saved.transactions.created) == 1
        assert await env.manual_txs(entity_id) == [
            (TxType.SELL, date(2025, 3, 10), D(20), D(1100))
        ]
        _reconciled(await env.timeline(entity_id))


class TestDeleting:
    @pytest.mark.asyncio
    async def test_a_holding_added_by_mistake_leaves_no_trace(self, env):
        env.at("2025-03-01")
        created = await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "100",
                        "5000",
                        "5000",
                        tx_options={"purchases": [_purchase("2025-02-10", 100, 50)]},
                    )
                ]
            }
        )
        entity_id = created.entity_id
        env.at("2025-03-05")
        await env.save(
            {
                "STOCK_ETF": [
                    _stock("100", "5000", "5100", (await env.entry(entity_id)).id)
                ]
            },
            entity_id=entity_id,
        )
        env.at("2025-03-10")
        entry = await env.entry(entity_id)

        deleted = await env.save(
            {"STOCK_ETF": []},
            entity_id=entity_id,
            discard_transactions_of=[entry.id],
            entries_added_by_mistake=[entry.id],
        )

        assert deleted.transactions.deleted == created.transactions.created
        assert await env.manual_txs(entity_id) == []
        result = await env.timeline(entity_id)
        assert result.points == []


class TestCompletingTheHistory:
    @pytest.mark.asyncio
    async def test_purchases_before_the_first_save_explain_it(self, env):
        entity_id = await _holding(env, shares="120", cost="5600", value="6000")
        env.at("2025-03-10")
        entry = await env.entry(entity_id)
        lots = await env.lots.execute(
            ManualHoldingRequest(entity_id, ProductType.STOCK_ETF, entry.id)
        )
        assert [(w.after, w.until, w.shares) for w in lots.purchase_windows] == [
            (None, date(2025, 3, 1), D(120))
        ]
        assert lots.trades_after == date(2025, 3, 1)

        changes = await env.history.execute(
            CompleteManualHistoryRequest(
                entity_id=entity_id,
                product_type=ProductType.STOCK_ETF,
                entry_id=entry.id,
                purchases=[
                    ManualPurchase(date(2025, 1, 10), D(80), D(45)),
                    ManualPurchase(date(2025, 2, 10), D(40), D(50)),
                ],
            )
        )

        assert len(changes.transactions.created) == 2
        # only transactions were added, the holding keeps its id
        assert changes.entry_id == entry.id
        result = await env.timeline(entity_id)
        by_day = _by_day(result)
        assert by_day[date(2025, 1, 10)].net_contributions == D(3600)
        assert by_day[date(2025, 3, 1)].net_contributions == D(5600)
        _reconciled(result)

    @pytest.mark.asyncio
    async def test_purchases_the_saves_cannot_show_are_refused(self, env):
        entity_id = await _holding(env)
        env.at("2025-03-10")
        entry = await env.entry(entity_id)

        with pytest.raises(InvalidManualTrade) as error:
            await env.history.execute(
                CompleteManualHistoryRequest(
                    entity_id=entity_id,
                    product_type=ProductType.STOCK_ETF,
                    entry_id=entry.id,
                    purchases=[ManualPurchase(date(2025, 3, 5), D(10), D(50))],
                )
            )
        assert error.value.reason == InvalidManualTradeReason.OUTSIDE_HISTORY

        with pytest.raises(InvalidManualTrade) as error:
            await env.history.execute(
                CompleteManualHistoryRequest(
                    entity_id=entity_id,
                    product_type=ProductType.STOCK_ETF,
                    entry_id=entry.id,
                    purchases=[ManualPurchase(date(2025, 2, 1), D(110), D(50))],
                )
            )
        assert error.value.reason == InvalidManualTradeReason.EXCEEDS_HISTORY

    @pytest.mark.asyncio
    async def test_a_later_increase_can_be_explained(self, env):
        entity_id = await _holding(env)
        env.at("2025-03-20")
        await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "120",
                        "6100",
                        "6600",
                        (await env.entry(entity_id)).id,
                        tx_options={"share_change": {"kind": "CORRECTION"}},
                    )
                ]
            },
            entity_id=entity_id,
        )
        env.at("2025-03-25")
        entry = await env.entry(entity_id)

        await env.history.execute(
            CompleteManualHistoryRequest(
                entity_id=entity_id,
                product_type=ProductType.STOCK_ETF,
                entry_id=entry.id,
                purchases=[ManualPurchase(date(2025, 3, 12), D(20), D(55))],
            )
        )

        result = await env.timeline(entity_id)
        by_day = _by_day(result)
        assert by_day[date(2025, 3, 11)].net_contributions == D(5000)
        assert by_day[date(2025, 3, 12)].net_contributions == D(6100)
        assert by_day[date(2025, 3, 20)].net_contributions == D(6100)
        # the purchase explains the whole increase, nothing is inferred
        assert result.warnings == []
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_a_preview_says_what_the_purchases_would_cost(self, env):
        entity_id = await _holding(env, shares="100", cost="5000", value="5000")
        env.at("2025-03-10")
        entry = await env.entry(entity_id)
        request = dict(
            entity_id=entity_id,
            product_type=ProductType.STOCK_ETF,
            entry_id=entry.id,
            preview=True,
        )

        partial = await env.history.execute(
            CompleteManualHistoryRequest(
                **request, purchases=[ManualPurchase(date(2025, 2, 1), D(60), D(45))]
            )
        )
        full = await env.history.execute(
            CompleteManualHistoryRequest(
                **request,
                purchases=[
                    ManualPurchase(date(2025, 2, 1), D(60), D(45)),
                    ManualPurchase(date(2025, 2, 10), D(40), D(46), D(4)),
                ],
            )
        )

        assert not partial.explains_everything
        assert not partial.can_update_cost
        assert full.explains_everything
        assert full.cost == D(4544)
        assert full.current_cost == D(5000)
        assert full.can_update_cost
        assert full.transactions.created == []
        assert await env.manual_txs(entity_id) == []

    @pytest.mark.asyncio
    async def test_can_take_the_cost_of_purchases_explaining_everything(self, env):
        entity_id = await _holding(env, shares="100", cost="5000", value="5000")
        env.at("2025-03-10")
        entry = await env.entry(entity_id)

        result = await env.history.execute(
            CompleteManualHistoryRequest(
                entity_id=entity_id,
                product_type=ProductType.STOCK_ETF,
                entry_id=entry.id,
                purchases=[ManualPurchase(date(2025, 2, 1), D(100), D(45))],
                update_cost=True,
            )
        )

        holding = await env.entry(entity_id)
        assert holding.initial_investment == D(4500)
        assert holding.shares == D(100)
        # the page follows the saved holding by its new id
        assert result.entry_id == holding.id
        assert result.entry_ids == {entry.id: holding.id}


class TestTransactionsPage:
    async def _with_purchase(self, env):
        env.at("2025-03-01")
        created = await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "120",
                        "6000",
                        "6000",
                        tx_options={"purchases": [_purchase("2025-02-10", 80, 45)]},
                    )
                ]
            }
        )
        stored = await env.transactions.get_by_entity_and_source(
            created.entity_id, DataSource.MANUAL
        )
        return created.entity_id, stored.investment[0]

    def _edited(self, tx, **changes):
        body = {
            "entity_id": str(tx.entity.id),
            "ref": tx.ref,
            "name": tx.name,
            "amount": str(tx.amount),
            "currency": tx.currency,
            "type": tx.type.value,
            "date": tx.date.isoformat(),
            "product_type": tx.product_type.value,
            "shares": str(tx.shares),
            "price": str(tx.price),
            "fees": str(tx.fees),
            "isin": tx.isin,
        }
        body.update(changes)
        return map_manual_transaction(body, tx_id=tx.id)

    @pytest.mark.asyncio
    async def test_a_new_price_moves_the_cost_silently(self, env):
        entity_id, tx = await self._with_purchase(env)
        env.at("2025-03-10")

        await env.update_tx.execute(
            UpdateManualTransactionRequest(
                tx=self._edited(tx, price="46", amount="3680")
            )
        )

        holding = await env.entry(entity_id)
        assert holding.shares == D(120)
        assert holding.initial_investment == D(6080)

    @pytest.mark.asyncio
    async def test_a_new_share_count_moves_the_holding_when_asked(self, env):
        entity_id, tx = await self._with_purchase(env)
        env.at("2025-03-10")

        await env.update_tx.execute(
            UpdateManualTransactionRequest(
                tx=self._edited(tx, shares="70", amount="3150"), adjust_position=False
            )
        )
        assert (await env.entry(entity_id)).shares == D(120)

        stored = await env.transactions.get_by_id(tx.id)
        await env.update_tx.execute(
            UpdateManualTransactionRequest(
                tx=self._edited(stored, shares="90", amount="4050"),
                adjust_position=True,
            )
        )
        holding = await env.entry(entity_id)
        assert holding.shares == D(140)
        assert holding.initial_investment == D(6900)

    @pytest.mark.asyncio
    async def test_an_edited_amount_leaves_the_cost_in_cents(self, env):
        entity_id, tx = await self._with_purchase(env)
        env.at("2025-03-10")

        await env.update_tx.execute(
            UpdateManualTransactionRequest(
                tx=self._edited(tx, price="45.01254166", amount="3601.0033")
            )
        )

        holding = await env.entry(entity_id)
        assert str(holding.initial_investment) == "6001.00"

    @pytest.mark.asyncio
    async def test_deleting_a_purchase_can_take_its_shares_off(self, env):
        entity_id, tx = await self._with_purchase(env)
        env.at("2025-03-10")

        await env.delete_tx.execute(tx.id, adjust_position=True)

        holding = await env.entry(entity_id)
        assert holding.shares == D(40)
        assert holding.initial_investment == D(2400)
        assert await env.manual_txs(entity_id) == []

    @pytest.mark.asyncio
    async def test_adding_a_sale_updates_the_holding(self, env):
        entity_id, _ = await self._with_purchase(env)
        env.at("2025-03-10")
        entry = await env.entry(entity_id)

        await env.add_tx.execute(
            AddManualTransactionRequest(
                txs=[
                    map_manual_transaction(
                        {
                            "entity_id": str(entity_id),
                            "ref": "manual-sale",
                            "name": entry.name,
                            "amount": "2200",
                            "currency": "EUR",
                            "type": "SELL",
                            "date": "2025-03-10T00:00:00",
                            "product_type": "STOCK_ETF",
                            "shares": "40",
                            "price": "55",
                            "fees": "0",
                            "isin": ISIN,
                        }
                    )
                ],
                update_position=True,
            )
        )

        holding = await env.entry(entity_id)
        assert holding.shares == D(80)
        assert holding.initial_investment == D(3600)
        _reconciled(await env.timeline(entity_id))

    @pytest.mark.asyncio
    async def test_a_date_no_save_shows_is_refused(self, env):
        entity_id, tx = await self._with_purchase(env)
        env.at("2025-03-10")

        with pytest.raises(InvalidManualTrade) as error:
            await env.update_tx.execute(
                UpdateManualTransactionRequest(
                    tx=self._edited(tx, date="2025-03-05T00:00:00")
                )
            )

        assert error.value.reason == InvalidManualTradeReason.UNCONFIRMED
        assert (await env.transactions.get_by_id(tx.id)).date.date() == date(
            2025, 2, 10
        )

    @pytest.mark.asyncio
    async def test_a_date_still_before_the_first_save_is_fine(self, env):
        entity_id, tx = await self._with_purchase(env)
        env.at("2025-03-10")

        await env.update_tx.execute(
            UpdateManualTransactionRequest(
                tx=self._edited(tx, date="2025-01-20T00:00:00")
            )
        )

        stored = await env.transactions.get_by_id(tx.id)
        assert stored.date.astimezone(tzlocal()).date() == date(2025, 1, 20)
        assert (await env.entry(entity_id)).initial_investment == D(6000)

    @pytest.mark.asyncio
    async def test_a_trade_added_without_the_position_has_to_fit_its_saves(self, env):
        entity_id, _ = await self._with_purchase(env)
        env.at("2025-03-10")
        entry = await env.entry(entity_id)

        with pytest.raises(InvalidManualTrade) as error:
            await env.add_tx.execute(
                AddManualTransactionRequest(
                    txs=[
                        map_manual_transaction(
                            {
                                "entity_id": str(entity_id),
                                "ref": "manual-late",
                                "name": entry.name,
                                "amount": "550",
                                "currency": "EUR",
                                "type": "BUY",
                                "date": "2025-03-05T00:00:00",
                                "product_type": "STOCK_ETF",
                                "shares": "10",
                                "price": "55",
                                "fees": "0",
                                "isin": ISIN,
                            }
                        )
                    ],
                    update_position=False,
                )
            )

        assert error.value.reason == InvalidManualTradeReason.UNCONFIRMED
        assert len(await env.manual_txs(entity_id)) == 1

    @pytest.mark.asyncio
    async def test_the_transactions_page_lists_a_holdings_transactions(self, env):
        entity_id, tx = await self._with_purchase(env)
        env.at("2025-03-10")
        await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "120",
                        "6000",
                        "6000",
                        entry_id=(await env.entry(entity_id)).id,
                    ),
                    _stock(
                        "5",
                        "500",
                        "500",
                        name="Other",
                        isin="IE00OTHER001",
                        tx_options={"purchases": [_purchase("2025-03-10", 5, 100)]},
                    ),
                ]
            },
            entity_id=entity_id,
        )

        listed = await env.transactions.get_by_filters(
            TransactionQueryRequest(
                limit=50,
                entities=[entity_id],
                holding=HoldingTransactionsFilter(ProductType.STOCK_ETF, ISIN),
            )
        )

        assert [item.id for item in listed] == [tx.id]

    @pytest.mark.asyncio
    async def test_rows_list_their_transactions(self, env):
        entity_id, tx = await self._with_purchase(env)

        [summary] = await env.summary.execute(ProductType.STOCK_ETF)

        assert summary.entity_id == entity_id
        assert summary.entry_id == (await env.entry(entity_id)).id
        assert summary.transaction_ids == [tx.id]
        # 40 of its 120 shares are still unexplained
        assert summary.can_complete_history is True

    @pytest.mark.asyncio
    async def test_a_fully_explained_row_has_no_history_to_complete(self, env):
        env.at("2025-03-01")
        await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "120",
                        "5400",
                        "6000",
                        tx_options={"purchases": [_purchase("2025-02-10", 120, 45)]},
                    )
                ]
            }
        )

        [summary] = await env.summary.execute(ProductType.STOCK_ETF)

        assert len(summary.transaction_ids) == 1
        assert summary.can_complete_history is False


def _amounts(txs):
    return [str(tx.amount) for tx in txs]


class TestMoneyPrecision:
    """Amounts typed are kept as they are, and every amount worked out is in
    the currency's precision."""

    @pytest.mark.asyncio
    async def test_a_fund_bought_by_amount_keeps_the_amount(self, env):
        env.at("2025-03-01")
        created = await env.save({"FUND": [_fund("12.75", "821.41", "821.41")]})
        entity_id = created.entity_id
        env.at("2025-03-10")
        fund = await env.entry(entity_id, ProductType.FUND)
        request = TradeManualPositionRequest(
            entity_id=entity_id,
            product_type=ProductType.FUND,
            entry_id=fund.id,
            kind=TxType.BUY,
            date=date(2025, 3, 10),
            # the shares 500 buys at the day's price, as the form works them out
            shares=D("7.778215"),
            price=D("64.2821"),
            amount=D(500),
        )

        preview = await env.trade.execute(replace(request, preview=True))
        stored = await env.trade.execute(request)

        assert str(preview.initial_investment) == "1321.41"
        assert str(stored.initial_investment) == "1321.41"
        holding = await env.entry(entity_id, ProductType.FUND)
        assert str(holding.initial_investment) == "1321.41"
        assert holding.shares == D("20.528215")
        [tx] = (
            await env.transactions.get_by_entity_and_source(
                entity_id, DataSource.MANUAL
            )
        ).investment
        assert tx.amount == D(500)
        assert tx.shares == D("7.778215")

    @pytest.mark.asyncio
    async def test_shares_times_price_is_rounded_to_cents(self, env):
        env.at("2025-03-01")
        created = await env.save({"FUND": [_fund("12.75", "821.41", "821.41")]})
        entity_id = created.entity_id
        env.at("2025-03-10")
        fund = await env.entry(entity_id, ProductType.FUND)

        await env.trade.execute(
            TradeManualPositionRequest(
                entity_id=entity_id,
                product_type=ProductType.FUND,
                entry_id=fund.id,
                kind=TxType.BUY,
                date=date(2025, 3, 10),
                shares=D("7.778215"),
                price=D("64.2821"),
            )
        )

        stored = await env.transactions.get_by_entity_and_source(
            entity_id, DataSource.MANUAL
        )
        assert _amounts(stored.investment) == ["500.00"]
        holding = await env.entry(entity_id, ProductType.FUND)
        assert str(holding.initial_investment) == "1321.41"

    @pytest.mark.asyncio
    async def test_a_purchase_typed_as_an_amount_keeps_it(self, env):
        env.at("2025-03-10")
        created = await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "7.778215",
                        "500",
                        "500",
                        tx_options={
                            "purchases": [
                                {
                                    "date": "2025-03-05",
                                    "shares": "7.778215",
                                    "price": "64.2821",
                                    "amount": "500",
                                }
                            ]
                        },
                    )
                ]
            }
        )

        stored = await env.transactions.get_by_entity_and_source(
            created.entity_id, DataSource.MANUAL
        )
        assert [tx.amount for tx in stored.investment] == [D(500)]

    @pytest.mark.asyncio
    async def test_a_partial_sale_leaves_cents(self, env):
        env.at("2025-03-01")
        created = await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "3",
                        "100",
                        "120",
                        tx_options={
                            "purchases": [_purchase("2025-02-10", 3, "33.33", "0.01")]
                        },
                    )
                ]
            }
        )
        entity_id = created.entity_id
        env.at("2025-03-10")
        entry = await env.entry(entity_id)

        sale = await env.trade.execute(
            _trade(entity_id, entry, TxType.SELL, "2025-03-10", "1", "40")
        )

        # a third of 100 is 33.33, the rest stays invested
        assert str(sale.cost_sold) == "33.33"
        assert str(sale.proceeds) == "40.00"
        assert str(sale.realized_gain) == "6.67"
        assert str(sale.initial_investment) == "66.67"
        assert str((await env.entry(entity_id)).initial_investment) == "66.67"


class TestFunds:
    @pytest.mark.asyncio
    async def test_a_fund_in_a_portfolio_reconciles_its_trades(self, env):
        env.at("2025-03-01")
        portfolio = {"id": "11111111-1111-1111-1111-111111111111", "name": "Pension"}
        created = await env.save(
            {
                "FUND_PORTFOLIO": [
                    {
                        "id": portfolio["id"],
                        "name": "Pension",
                        "currency": "EUR",
                        "initial_investment": 1000,
                        "market_value": 1000,
                    }
                ],
                "FUND": [
                    _fund(
                        "100",
                        "1000",
                        "1000",
                        portfolio=portfolio,
                        tx_options={"purchases": [_purchase("2025-02-01", 100, 10)]},
                    )
                ],
            }
        )
        entity_id = created.entity_id
        env.at("2025-03-15")
        fund = await env.entry(entity_id, ProductType.FUND)
        await env.trade.execute(
            TradeManualPositionRequest(
                entity_id=entity_id,
                product_type=ProductType.FUND,
                entry_id=fund.id,
                kind=TxType.BUY,
                date=date(2025, 3, 15),
                shares=D(50),
                price=D(11),
            )
        )

        saved = await env.entry(entity_id, ProductType.FUND)
        assert saved.shares == D(150)
        assert saved.portfolio is not None and saved.portfolio.name == "Pension"
        result = await env.timeline(entity_id, ProductType.FUND)
        by_day = _by_day(result)
        assert by_day[date(2025, 2, 1)].net_contributions == D(1000)
        assert by_day[date(2025, 3, 15)].net_contributions == D(1550)
        # the purchase before the first save is replayed at book, no price known
        assert result.warnings == [GainsWarning.REPLAYED_POSITIONS]
        _reconciled(result)


class TestConnectedEntity:
    @pytest.mark.asyncio
    async def test_a_hand_kept_holding_next_to_reported_ones(self, env):
        entity = Entity(
            id=uuid4(),
            name="Connected broker",
            natural_id="broker",
            type=EntityType.FINANCIAL_INSTITUTION,
            origin=EntityOrigin.NATIVE,
            icon_url=None,
        )
        await env.entities.insert(entity)
        env.at("2025-03-01")
        await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "100",
                        "5000",
                        "5000",
                        tx_options={"purchases": [_purchase("2025-02-10", 100, 50)]},
                    )
                ]
            },
            entity_id=entity.id,
        )
        env.at("2025-03-10")
        entry = await env.entry(entity.id)
        await env.trade.execute(
            _trade(entity.id, entry, TxType.SELL, "2025-03-10", "40", "60")
        )

        result = await env.timeline(entity.id)
        by_day = _by_day(result)
        assert by_day[date(2025, 2, 10)].net_contributions == D(5000)
        assert by_day[date(2025, 3, 10)].value == D(3600)
        assert by_day[date(2025, 3, 10)].net_contributions == D(2600)
        _reconciled(result)


def test_dates_are_compared_by_local_day():
    moment = datetime(2025, 3, 1, 0, 30, tzinfo=tzlocal())
    assert manual_holdings_common.local_day(moment) == date(2025, 3, 1)
    assert (
        manual_holdings_common.local_midnight(date(2025, 3, 1)) + timedelta(minutes=30)
        == moment
    )
