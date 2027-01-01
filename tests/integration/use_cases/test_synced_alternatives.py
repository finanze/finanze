import sqlite3
from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
import pytest_asyncio
from dateutil.tz import tzlocal

from application.use_cases.alternative_valuation_common import (
    AlternativeValuationLedger,
)
from application.use_cases.fetch_financial_data import FetchFinancialDataImpl
from domain.data_init import DatasourceInitContext
from domain.dezimal import Dezimal
from domain.entity_account import EntityAccount
from domain.fetch_record import DataSource
from domain.global_position import (
    AlternativeCategory,
    AlternativeDetail,
    AlternativeInfo,
    AlternativeInvestments,
    AlternativeState,
    AlternativeStructure,
    AlternativeValuation,
    AlternativeValueSource,
    GlobalPosition,
    HistoricalPosition,
    PositionQueryRequest,
    ProductType,
)
from domain.historic import AlternativeEntry, HistoricState
from domain.native_entities import SEGO
from domain.transactions import AlternativeTx, Transactions, TxType
from infrastructure.repository.alternatives.alternative_valuation_repository import (
    AlternativeValuationRepository,
)
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.upgrader import DatabaseUpgrader
from infrastructure.repository.db.version_registry import versions
from infrastructure.repository.entity_account.entity_account_repository import (
    EntityAccountRepository,
)
from infrastructure.repository.historic.historic_repository import (
    HistoricSQLRepository,
)
from infrastructure.repository.networth_timeline.networth_timeline_repository import (
    NetworthTimelineSQLRepository,
)
from infrastructure.repository.position.position_repository import (
    PositionSQLRepository,
)
from infrastructure.repository.transaction.transaction_repository import (
    TransactionSQLRepository,
)

NOW = datetime.now(tzlocal())


def _detail(name, **changes):
    return AlternativeDetail(
        **{
            "id": uuid4(),
            "key": name.lower().replace(" ", "-"),
            "name": name,
            "structure": AlternativeStructure.EQUITY,
            "category": AlternativeCategory.STARTUP,
            "amount": Dezimal(1000),
            "currency": "EUR",
            "start": NOW - timedelta(days=300),
            "info": AlternativeInfo(tax_relief=True),
            **changes,
        }
    )


def _tx(name, tx_type, amount, days_ago):
    return AlternativeTx(
        id=uuid4(),
        ref=uuid4().hex,
        name=name,
        amount=Dezimal(amount),
        net_amount=Dezimal(amount),
        currency="EUR",
        type=tx_type,
        date=NOW - timedelta(days=days_ago),
        entity=SEGO,
        source=DataSource.REAL,
        product_type=ProductType.ALTERNATIVE,
        fees=Dezimal(0),
        retentions=Dezimal(0),
    )


class Env:
    def __init__(self, db):
        self.positions = PositionSQLRepository(db)
        self.transactions = TransactionSQLRepository(db)
        self.historic = HistoricSQLRepository(db)
        self.valuations = AlternativeValuationRepository(db)
        self.accounts = EntityAccountRepository(db)
        self.account_id = uuid4()
        self.fetch = FetchFinancialDataImpl(
            position_port=self.positions,
            auto_contr_port=AsyncMock(),
            transaction_port=self.transactions,
            historic_port=self.historic,
            entity_fetchers={},
            config_port=AsyncMock(),
            credentials_port=AsyncMock(),
            sessions_port=AsyncMock(),
            last_fetches_port=AsyncMock(),
            crypto_asset_registry_port=AsyncMock(),
            crypto_asset_info_provider=AsyncMock(),
            transaction_handler_port=MagicMock(),
            keychain_loader=AsyncMock(),
            entity_account_port=self.accounts,
            loan_calculator=AsyncMock(),
            real_estate_port=AsyncMock(),
            feature_flag_port=MagicMock(),
            fetch_pointers_port=AsyncMock(),
            transaction_label_port=AsyncMock(),
            transaction_labeler=AsyncMock(),
            stock_identity_port=AsyncMock(),
            valuation_ledger=AlternativeValuationLedger(
                self.valuations, NetworthTimelineSQLRepository(db)
            ),
        )

    async def save(self, days_ago, *entries):
        await self.positions.save(
            GlobalPosition(
                id=uuid4(),
                entity=SEGO,
                entity_account_id=self.account_id,
                date=NOW - timedelta(days=days_ago),
                products={
                    ProductType.ALTERNATIVE: AlternativeInvestments(list(entries))
                },
            )
        )

    async def held(self):
        grouped = await self.positions.get_last_grouped_by_entity(
            PositionQueryRequest(products=[ProductType.ALTERNATIVE])
        )
        [position] = grouped.values()
        return {e.name: e for e in position.products[ProductType.ALTERNATIVE].entries}

    async def build_historic(self, entries, txs):
        for tx in txs:
            tx.entity_account_id = self.account_id
        await self.transactions.save(Transactions(investment=txs))
        built = await self.fetch.build_historic(
            SEGO,
            HistoricalPosition(
                {ProductType.ALTERNATIVE: AlternativeInvestments(entries)}
            ),
            AsyncMock(),
            entity_account_id=self.account_id,
        )
        await self.historic.save(built)
        stored = [
            await self.historic.get_by_id(entry.id, fetch_related_txs=True)
            for entry in built
        ]
        return {entry.name: entry for entry in stored}


@pytest_asyncio.fixture
async def env():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    db = DBClient(connection)
    await DatabaseUpgrader(
        db, versions, DatasourceInitContext(config=AsyncMock())
    ).upgrade()
    env = Env(db)
    await env.accounts.create(
        EntityAccount(id=env.account_id, entity_id=SEGO.id, created_at=NOW)
    )
    yield env
    connection.close()


class TestPosition:
    @pytest.mark.asyncio
    async def test_every_detail_survives_being_saved(self, env):
        loan = _detail(
            "A Film",
            structure=AlternativeStructure.LENDING,
            category=AlternativeCategory.AUDIOVISUAL,
            interest_rate=Dezimal("0.135"),
            maturity=date(2027, 10, 9),
            pending_amount=Dezimal(600),
            info=None,
        )
        await env.save(0, _detail("Acme", state=AlternativeState.LISTED), loan)

        held = await env.held()

        assert held["Acme"].state == AlternativeState.LISTED
        assert held["Acme"].info == AlternativeInfo(tax_relief=True)
        assert held["Acme"].interest_rate is None
        assert held["Acme"].maturity is None
        assert held["A Film"].interest_rate == Dezimal("0.135")
        assert held["A Film"].maturity == date(2027, 10, 9)
        assert held["A Film"].pending_amount == Dezimal(600)
        assert held["A Film"].market_value == Dezimal(600)
        assert held["A Film"].info is None

    @pytest.mark.asyncio
    async def test_the_value_told_by_the_user_survives_a_sync(self, env):
        await env.save(10, _detail("Acme"))
        await env.valuations.save(
            AlternativeValuation(
                id=uuid4(),
                entity_id=SEGO.id,
                entity_account_id=env.account_id,
                asset_key="acme",
                date=(NOW - timedelta(days=5)).date(),
                value=Dezimal(1880),
                pending_amount=Dezimal(1000),
            )
        )
        synced = _detail("Acme", amount=Dezimal(1200))
        alternatives = AlternativeInvestments([synced])

        await env.fetch._valuation_ledger.apply(SEGO.id, env.account_id, alternatives)
        await env.save(0, synced)

        stake = (await env.held())["Acme"]
        assert stake.market_value == Dezimal(2080)
        assert stake.value_source == AlternativeValueSource.VALUATION
        assert [v.value for v in stake.valuations] == [Dezimal(1880)]

    @pytest.mark.asyncio
    async def test_the_values_of_another_account_are_not_used(self, env):
        other = uuid4()
        await env.accounts.create(
            EntityAccount(id=other, entity_id=SEGO.id, created_at=NOW)
        )
        await env.valuations.save(
            AlternativeValuation(
                id=uuid4(),
                entity_id=SEGO.id,
                entity_account_id=other,
                asset_key="acme",
                date=NOW.date(),
                value=Dezimal(1880),
                pending_amount=Dezimal(1000),
            )
        )
        stake = _detail("Acme")

        await env.fetch._valuation_ledger.apply(
            SEGO.id, env.account_id, AlternativeInvestments([stake])
        )

        assert stake.market_value == Dezimal(1000)
        assert stake.valuations == []


class TestHistoric:
    @pytest.mark.asyncio
    async def test_how_each_investment_ended(self, env):
        ended = NOW - timedelta(days=20)
        entries = [
            _detail("Held"),
            _detail(
                "Sold",
                state=AlternativeState.SOLD,
                pending_amount=Dezimal(0),
                ended=ended,
            ),
            _detail(
                "Lost",
                state=AlternativeState.FAILED,
                pending_amount=Dezimal(0),
                ended=ended,
            ),
            _detail(
                "Loan",
                structure=AlternativeStructure.LENDING,
                category=AlternativeCategory.OTHER,
                interest_rate=Dezimal("0.1"),
                maturity=ended.date(),
                state=AlternativeState.REPAID,
                pending_amount=Dezimal(0),
                ended=ended,
            ),
        ]
        txs = [
            *(_tx(entry.name, TxType.INVESTMENT, 1000, 300) for entry in entries),
            _tx("Sold", TxType.SELL, 2500, 20),
            _tx("Loan", TxType.REPAYMENT, 1000, 12),
            _tx("Loan", TxType.INTEREST, 90, 12),
        ]

        historic = await env.build_historic(entries, txs)

        assert all(isinstance(entry, AlternativeEntry) for entry in historic.values())
        assert historic["Held"].state == AlternativeState.ACTIVE.value
        assert historic["Held"].effective_maturity is None
        assert historic["Sold"].state == HistoricState.COMPLETED.value
        assert historic["Sold"].returned == Dezimal(2500)
        assert historic["Sold"].structure == AlternativeStructure.EQUITY
        assert historic["Sold"].info == AlternativeInfo(tax_relief=True)
        assert historic["Lost"].state == HistoricState.DEFAULTED.value
        assert historic["Lost"].effective_maturity == ended
        assert historic["Loan"].state == HistoricState.COMPLETED.value
        assert historic["Loan"].effective_maturity == NOW - timedelta(days=12)
        assert historic["Loan"].interests == Dezimal(90)
