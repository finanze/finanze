import sqlite3
from datetime import date, datetime
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from dateutil.tz import tzlocal

import application.use_cases.manual_transaction_common as manual_transaction_common
import application.use_cases.partial_amortize_manual_investment as partial_amortize
import application.use_cases.save_alternative_valuation as save_valuation
import application.use_cases.settle_manual_investment as settle_investment
import application.use_cases.unsettle_manual_investment as unsettle_investment
import application.use_cases.update_position as update_position
from application.use_cases.alternative_valuation_common import (
    AlternativeValuationLedger,
)
from application.use_cases.delete_alternative_valuation import (
    DeleteAlternativeValuationImpl,
)
from application.use_cases.get_gains_timeline import GetGainsTimelineImpl
from application.use_cases.get_historic import GetHistoricImpl
from application.use_cases.manual_deposit_common import ManualDepositLedger
from application.use_cases.manual_historic_common import (
    ManualHistoricWriter,
    load_manual_position,
)
from application.use_cases.manual_position_snapshot import (
    ManualPositionSnapshotWriter,
)
from application.use_cases.partial_amortize_manual_investment import (
    PartialAmortizeManualInvestmentImpl,
)
from application.use_cases.save_alternative_valuation import (
    SaveAlternativeValuationImpl,
)
from application.use_cases.settle_manual_investment import SettleManualInvestmentImpl
from application.use_cases.unsettle_manual_investment import (
    UnsettleManualInvestmentImpl,
)
from application.use_cases.update_position import UpdatePositionImpl
from domain.data_init import DatasourceInitContext
from domain.dezimal import Dezimal
from domain.exception.exceptions import (
    AlternativeInvestmentNotFound,
    AlternativeValuationNotFound,
    InvalidAlternativeValuation,
)
from domain.fetch_record import DataSource
from domain.gains_timeline import GainsAssetFilter, GainsTimelineQuery
from domain.global_position import (
    AlternativeCategory,
    AlternativeState,
    AlternativeStructure,
    AlternativeValueSource,
    ProductType,
    SaveAlternativeValuationRequest,
    UpdatePositionRequest,
)
from domain.historic import (
    HistoricQueryRequest,
    HistoricState,
    PartialAmortizeManualInvestmentRequest,
    SettleManualInvestmentRequest,
    UnsettleManualInvestmentRequest,
)
from domain.manual_entry_options import ManualEntryOptions
from domain.transactions import TxType
from infrastructure.controller.mappers.manual_position_mapper import (
    map_manual_products,
)
from infrastructure.repository.alternatives.alternative_valuation_repository import (
    AlternativeValuationRepository,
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


def _at(year, month, day):
    return datetime(year, month, day, 12, tzinfo=tzlocal())


def _stake(**changes):
    return {
        "name": "Acme Robots",
        "structure": "EQUITY",
        "category": "STARTUP",
        "amount": 1000,
        "currency": "EUR",
        "start": "2025-01-10",
        "info": {"tax_relief": True, "entry_company_value": 2000000},
        **changes,
    }


def _loan(**changes):
    return {
        "name": "A Film",
        "structure": "LENDING",
        "category": "AUDIOVISUAL",
        "amount": 500,
        "currency": "EUR",
        "start": "2025-01-10",
        "interest_rate": 0.1,
        "maturity": "2026-01-10",
        **changes,
    }


class Env:
    def __init__(self, db, monkeypatch):
        self._monkeypatch = monkeypatch
        self.entities = EntitySQLRepository(db)
        self.positions = PositionSQLRepository(db)
        self.transactions = TransactionSQLRepository(db)
        self.imports = VirtualImportRepository(db)
        self.historic = HistoricSQLRepository(db)
        self.valuations = AlternativeValuationRepository(db)
        self.networth = NetworthTimelineSQLRepository(db)
        ledger = AlternativeValuationLedger(self.valuations, self.networth)
        handler = TransactionHandler(client=db)
        writer = ManualPositionSnapshotWriter(
            position_port=self.positions,
            manual_position_data_port=ManualPositionDataSQLRepository(db),
            virtual_import_registry=self.imports,
            real_estate_port=AsyncMock(),
            loan_calculator=AsyncMock(),
        )
        self.update = UpdatePositionImpl(
            self.entities,
            self.positions,
            AsyncMock(),
            AsyncMock(),
            handler,
            self.imports,
            writer,
            ManualHistoricWriter(
                self.historic, self.transactions, self.imports, ledger
            ),
            ManualDepositLedger(
                self.transactions, self.imports, position_port=self.positions
            ),
            valuation_port=self.valuations,
        )
        settlement = dict(
            entity_port=self.entities,
            position_port=self.positions,
            transaction_port=self.transactions,
            historic_port=self.historic,
            virtual_import_registry=self.imports,
            snapshot_writer=writer,
            transaction_handler_port=handler,
            valuation_ledger=ledger,
        )
        self.settle = SettleManualInvestmentImpl(**settlement)
        self.amortize = PartialAmortizeManualInvestmentImpl(**settlement)
        settlement.pop("entity_port")
        self.unsettle = UnsettleManualInvestmentImpl(**settlement)
        self.save_valuation = SaveAlternativeValuationImpl(
            self.valuations, ledger, self.positions, self.imports, writer, handler
        )
        self.delete_valuation = DeleteAlternativeValuationImpl(
            self.valuations, ledger, handler
        )
        exchange_rates = AsyncMock()
        exchange_rates.get.return_value = {}
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        self.timeline = GetGainsTimelineImpl(
            GainsTimelineSQLRepository(db), exchange_rates, self.entities, metal
        )
        self.get_historic = GetHistoricImpl(self.historic, self.entities)
        self.entity_id = None

    def at(self, moment: datetime):
        class Frozen(datetime):
            @classmethod
            def now(cls, tz=None):
                return moment.astimezone(tz) if tz else moment

        for module in (
            update_position,
            save_valuation,
            settle_investment,
            unsettle_investment,
            partial_amortize,
            manual_transaction_common,
        ):
            self._monkeypatch.setattr(module, "datetime", Frozen)

    async def write(self, *entries, amount_changes=()):
        """``amount_changes`` has what the new amount of each entry means."""
        result = await self.update.execute(
            UpdatePositionRequest(
                products=map_manual_products({"ALTERNATIVE": list(entries)}),
                entity_id=self.entity_id,
                new_entity_name=None if self.entity_id else "My startups",
                entry_options={
                    ProductType.ALTERNATIVE: [
                        ManualEntryOptions(amount_change=change)
                        for change in amount_changes
                    ]
                },
            )
        )
        self.entity_id = self.entity_id or result.entity_id

    async def entries(self):
        position = await load_manual_position(
            self.imports, self.positions, self.entity_id
        )
        alternatives = position.products.get(ProductType.ALTERNATIVE)
        return alternatives.entries if alternatives else []

    async def entry(self):
        [entry] = await self.entries()
        return entry

    async def value(self, key, day, value, **changes):
        return await self.save_valuation.execute(
            SaveAlternativeValuationRequest(
                **{
                    "entity_id": self.entity_id,
                    "key": key,
                    "date": day,
                    "value": Dezimal(value),
                    **changes,
                }
            )
        )

    async def sell(self, entry, day, **changes):
        await self.settle.execute(
            SettleManualInvestmentRequest(
                entity_id=self.entity_id,
                entry_id=entry.id,
                product_type=ProductType.ALTERNATIVE,
                maturity=day,
                create_investment_tx=True,
                **changes,
            )
        )

    async def sell_part(self, entry, day, **changes):
        await self.amortize.execute(
            PartialAmortizeManualInvestmentRequest(
                entity_id=self.entity_id,
                entry_id=entry.id,
                product_type=ProductType.ALTERNATIVE,
                date=day,
                create_investment_tx=True,
                **changes,
            )
        )

    async def historic_entry(self):
        [entry] = (await self.get_historic.execute(HistoricQueryRequest())).entries
        return entry

    async def txs(self):
        stored = await self.transactions.get_by_entity_and_source(
            self.entity_id, DataSource.MANUAL
        )
        return sorted((tx.date.date(), tx.type, tx.amount) for tx in stored.investment)

    async def gains(self):
        result = await self.timeline.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.ALTERNATIVE)],
                entities=[self.entity_id],
            )
        )
        return {point.date: point.metrics for point in result.points}


@pytest_asyncio.fixture
async def env(monkeypatch):
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    db = DBClient(connection)
    await DatabaseUpgrader(
        db, versions, DatasourceInitContext(config=AsyncMock())
    ).upgrade()
    yield Env(db, monkeypatch)
    connection.close()


class TestValuations:
    @pytest.mark.asyncio
    async def test_a_new_stake_is_worth_what_was_paid(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_stake())

        stake = await env.entry()

        assert stake.key
        assert stake.structure == AlternativeStructure.EQUITY
        assert stake.category == AlternativeCategory.STARTUP
        assert stake.market_value == Dezimal(1000)
        assert stake.value_source == AlternativeValueSource.COST
        assert stake.info.tax_relief is True
        assert stake.info.entry_company_value == Dezimal(2000000)
        assert stake.valuations == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "told, kept",
        [
            (" Farm land ", "Farm land"),
            ("energy", "ENERGY"),
            ("   ", "OTHER"),
        ],
    )
    async def test_a_category_can_have_any_name(self, env, told, kept):
        env.at(_at(2025, 3, 1))
        await env.write(_stake(category=told))
        stake = await env.entry()
        assert stake.category == kept

        env.at(_at(2025, 9, 1))
        await env.sell(stake, _at(2025, 9, 1), proceeds=Dezimal(1200))
        closed = await env.historic_entry()
        assert closed.category == kept

        await env.unsettle.execute(UnsettleManualInvestmentRequest(entry_id=closed.id))
        assert (await env.entry()).category == kept

    @pytest.mark.asyncio
    async def test_the_value_given_when_adding_it_is_a_valuation(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_stake(market_value=1500))

        stake = await env.entry()

        assert stake.market_value == Dezimal(1500)
        assert stake.value_source == AlternativeValueSource.VALUATION
        assert [(v.date, v.value) for v in stake.valuations] == [
            (date(2025, 3, 1), Dezimal(1500))
        ]

    @pytest.mark.asyncio
    async def test_editing_keeps_the_valuations_and_adds_the_new_capital(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_stake())
        stake = await env.entry()
        env.at(_at(2025, 6, 1))
        await env.value(stake.key, date(2025, 6, 1), 2000)
        env.at(_at(2025, 9, 1))
        stake = await env.entry()

        await env.write(
            _stake(id=str(stake.id), key=stake.key, name="Acme", amount=1400)
        )

        edited = await env.entry()
        assert edited.key == stake.key
        assert edited.name == "Acme"
        assert edited.pending_amount == Dezimal(1400)
        assert edited.market_value == Dezimal(2400)
        assert len(edited.valuations) == 1

    @pytest.mark.asyncio
    async def test_a_key_nobody_knows_is_not_taken(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_stake(key="someone-else"))

        assert (await env.entry()).key != "someone-else"

    @pytest.mark.asyncio
    async def test_a_valuation_leaves_the_past_as_it_was(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_stake())
        key = (await env.entry()).key

        env.at(_at(2025, 6, 1))
        await env.value(key, date(2025, 6, 1), 3000, note="Series A")

        stake = await env.entry()
        assert stake.market_value == Dezimal(3000)
        assert stake.value_date == date(2025, 6, 1)
        assert stake.valuations[0].note == "Series A"
        metrics = await env.gains()
        assert metrics[date(2025, 5, 31)].value == Dezimal(1000)
        assert metrics[date(2025, 5, 31)].gain == Dezimal(0)
        assert metrics[date(2025, 6, 1)].value == Dezimal(3000)
        assert metrics[date(2025, 6, 1)].gain == Dezimal(2000)

    @pytest.mark.asyncio
    async def test_an_older_valuation_does_not_change_what_it_is_worth_now(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_stake())
        key = (await env.entry()).key
        env.at(_at(2025, 6, 1))
        await env.value(key, date(2025, 6, 1), 3000)

        await env.value(key, date(2025, 4, 1), 1200)

        stake = await env.entry()
        assert stake.market_value == Dezimal(3000)
        assert [v.value for v in stake.valuations] == [Dezimal(1200), Dezimal(3000)]

    @pytest.mark.asyncio
    async def test_a_second_valuation_of_the_day_replaces_the_first(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_stake())
        key = (await env.entry()).key
        await env.value(key, date(2025, 3, 1), 3000)

        await env.value(key, date(2025, 3, 1), 1800)

        stake = await env.entry()
        assert [v.value for v in stake.valuations] == [Dezimal(1800)]
        assert stake.market_value == Dezimal(1800)

    @pytest.mark.asyncio
    async def test_deleting_the_only_valuation_goes_back_to_what_was_paid(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_stake())
        key = (await env.entry()).key
        valuation = await env.value(key, date(2025, 3, 1), 3000)

        await env.delete_valuation.execute(valuation.id)

        stake = await env.entry()
        assert stake.valuations == []
        assert stake.market_value == Dezimal(1000)
        assert stake.value_source == AlternativeValueSource.COST
        with pytest.raises(AlternativeValuationNotFound):
            await env.delete_valuation.execute(valuation.id)

    @pytest.mark.asyncio
    async def test_a_company_can_be_worth_nothing(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_stake())

        await env.value((await env.entry()).key, date(2025, 3, 1), 0)

        stake = await env.entry()
        assert stake.market_value == Dezimal(0)
        assert stake.pending_amount == Dezimal(1000)

    @pytest.mark.asyncio
    async def test_rejects_what_cannot_be_valued(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_loan(), _stake())
        loan, stake = await env.entries()
        if loan.structure != AlternativeStructure.LENDING:
            loan, stake = stake, loan

        with pytest.raises(InvalidAlternativeValuation):
            await env.value(stake.key, date(2025, 3, 2), 100)
        with pytest.raises(InvalidAlternativeValuation):
            await env.value(stake.key, date(2025, 3, 1), -1)
        with pytest.raises(AlternativeInvestmentNotFound):
            await env.value(loan.key, date(2025, 3, 1), 100)
        with pytest.raises(AlternativeInvestmentNotFound):
            await env.value("unknown", date(2025, 3, 1), 100)


class TestStakes:
    @pytest.mark.asyncio
    async def test_sale_with_profit_and_undo(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_stake())
        stake = await env.entry()
        env.at(_at(2025, 9, 1))

        await env.sell(
            stake,
            _at(2025, 9, 1),
            proceeds=Dezimal(2500),
            fees=Dezimal(50),
            retentions=Dezimal(100),
        )

        assert await env.entries() == []
        assert await env.txs() == [
            (date(2025, 1, 10), TxType.INVESTMENT, Dezimal(1000)),
            (date(2025, 9, 1), TxType.SELL, Dezimal(2500)),
        ]
        entry = await env.historic_entry()
        assert entry.state == HistoricState.COMPLETED.value
        assert entry.product_type == ProductType.ALTERNATIVE
        assert entry.structure == AlternativeStructure.EQUITY
        assert entry.info.tax_relief is True
        assert entry.net_return == Dezimal(2350)
        metrics = await env.gains()
        assert metrics[date(2025, 9, 1)].value == Dezimal(0)
        assert metrics[date(2025, 9, 1)].gain == Dezimal(1350)

        await env.unsettle.execute(UnsettleManualInvestmentRequest(entry_id=entry.id))

        back = await env.entry()
        assert back.key == stake.key
        assert back.state == AlternativeState.ACTIVE
        assert back.market_value == Dezimal(1000)
        assert back.info.tax_relief is True
        assert [tx[1] for tx in await env.txs()] == [TxType.INVESTMENT]

    @pytest.mark.asyncio
    async def test_a_lost_stake_is_a_loss(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_stake())
        env.at(_at(2025, 9, 1))

        stake = await env.entry()
        await env.sell(stake, _at(2025, 9, 1), proceeds=Dezimal(0))

        assert await env.entries() == []
        entry = await env.historic_entry()
        assert entry.state == HistoricState.DEFAULTED.value
        assert entry.net_return == Dezimal(0)
        metrics = await env.gains()
        assert metrics[date(2025, 8, 31)].value == Dezimal(1000)
        assert metrics[date(2025, 9, 1)].value == Dezimal(0)
        assert metrics[date(2025, 9, 1)].gain == Dezimal(-1000)

        await env.unsettle.execute(UnsettleManualInvestmentRequest(entry_id=entry.id))

        back = await env.entry()
        assert back.key == stake.key
        assert back.state == AlternativeState.ACTIVE
        assert back.market_value == Dezimal(1000)

    @pytest.mark.asyncio
    async def test_partial_sale_keeps_the_rest_at_its_value(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_stake(market_value=3000))
        env.at(_at(2025, 9, 1))

        await env.sell_part(
            await env.entry(), _at(2025, 9, 1), amount=Dezimal(600), fees=Dezimal(10)
        )

        stake = await env.entry()
        assert stake.state == AlternativeState.PARTIALLY_SOLD
        assert stake.pending_amount == Dezimal(400)
        assert stake.market_value == Dezimal(2400)
        metrics = await env.gains()
        assert metrics[date(2025, 9, 1)].value == Dezimal(2400)
        assert metrics[date(2025, 9, 1)].gain == Dezimal(1990)

    @pytest.mark.asyncio
    async def test_partial_sale_above_the_cost_with_a_told_value(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_stake(market_value=3000))
        env.at(_at(2025, 9, 1))

        await env.sell_part(
            await env.entry(),
            _at(2025, 9, 1),
            amount=Dezimal(1500),
            remaining_value=Dezimal(1800),
        )

        stake = await env.entry()
        assert stake.pending_amount == Dezimal(0)
        assert stake.market_value == Dezimal(1800)
        metrics = await env.gains()
        assert metrics[date(2025, 9, 1)].value == Dezimal(1800)
        assert metrics[date(2025, 9, 1)].gain == Dezimal(2300)

    @pytest.mark.asyncio
    async def test_the_rest_of_a_partial_sale_can_be_lost(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_stake())
        env.at(_at(2025, 6, 1))
        await env.sell_part(await env.entry(), _at(2025, 6, 1), amount=Dezimal(400))
        env.at(_at(2025, 9, 1))

        await env.sell(await env.entry(), _at(2025, 9, 1), proceeds=Dezimal(0))

        entry = await env.historic_entry()
        assert entry.net_return == Dezimal(400)
        metrics = await env.gains()
        assert metrics[date(2025, 6, 1)].gain == Dezimal(0)
        assert metrics[date(2025, 9, 1)].value == Dezimal(0)
        assert metrics[date(2025, 9, 1)].gain == Dezimal(-600)


class TestLoans:
    @pytest.mark.asyncio
    async def test_collected_with_its_interest(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_loan())
        env.at(_at(2025, 6, 1))
        await env.sell_part(await env.entry(), _at(2025, 6, 1), amount=Dezimal(200))
        loan = await env.entry()
        assert loan.pending_amount == loan.market_value == Dezimal(300)
        assert loan.state == AlternativeState.ACTIVE
        assert loan.interest_rate == Dezimal("0.1")
        env.at(_at(2026, 1, 10))

        await env.sell(loan, _at(2026, 1, 10), interests=Dezimal(40))

        assert await env.txs() == [
            (date(2025, 1, 10), TxType.INVESTMENT, Dezimal(500)),
            (date(2025, 6, 1), TxType.REPAYMENT, Dezimal(200)),
            (date(2026, 1, 10), TxType.INTEREST, Dezimal(40)),
            (date(2026, 1, 10), TxType.REPAYMENT, Dezimal(300)),
        ]
        entry = await env.historic_entry()
        assert entry.state == HistoricState.COMPLETED.value
        assert entry.net_return == Dezimal(540)
        metrics = await env.gains()
        # it is held since it was lent, though it was added two months later
        assert min(metrics) == date(2025, 1, 10)
        for day, held in (
            (date(2025, 1, 10), 500),
            (date(2025, 5, 31), 500),
            (date(2025, 6, 1), 300),
        ):
            assert (metrics[day].value, metrics[day].gain) == (held, 0)
        assert metrics[date(2026, 1, 10)].gain == Dezimal(40)

    @pytest.mark.asyncio
    async def test_the_interest_already_paid_is_not_counted_again(self, env):
        env.at(_at(2025, 3, 1))
        await env.write(_loan())
        env.at(_at(2025, 7, 10))
        await env.sell_part(
            await env.entry(),
            _at(2025, 7, 10),
            amount=Dezimal(0),
            interests=Dezimal(20),
        )
        assert (await env.entry()).pending_amount == Dezimal(500)
        env.at(_at(2026, 1, 10))

        await env.sell(await env.entry(), _at(2026, 1, 10))

        assert await env.txs() == [
            (date(2025, 1, 10), TxType.INVESTMENT, Dezimal(500)),
            (date(2025, 7, 10), TxType.INTEREST, Dezimal(20)),
            (date(2026, 1, 10), TxType.INTEREST, Dezimal(30)),
            (date(2026, 1, 10), TxType.REPAYMENT, Dezimal(500)),
        ]

    @pytest.mark.asyncio
    async def test_a_value_is_ignored(self, env):
        env.at(_at(2025, 3, 1))

        await env.write(_loan(market_value=900))

        assert (await env.entry()).market_value == Dezimal(500)
