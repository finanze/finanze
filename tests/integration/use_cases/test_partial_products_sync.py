import sqlite3
from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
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
from domain.entity import Feature
from domain.entity_account import EntityAccount
from domain.fetch_result import FetchOptions, FetchResultCode
from domain.global_position import AlternativeValuation, ProductType
from domain.historic import HistoricQueryRequest
from domain.native_entities import SEGO
from infrastructure.client.entity.financial.sego.sego_fetcher import SegoFetcher
from infrastructure.config.base_config import BASE_CONFIG
from infrastructure.repository.alternatives.alternative_valuation_repository import (
    AlternativeValuationRepository,
)
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.transaction_handler import TransactionHandler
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

FEATURES = [Feature.POSITION, Feature.TRANSACTIONS, Feature.HISTORIC]
INVOICE = {
    "nombreOperacion": "An invoice",
    "inversionOperacionId": 1,
    "importe": 50,
    "tasaInteres": 10,
    "tasaInteresDemora": None,
    "tipoOperacionCodigo": "con-seguro",
    "tipoEstadoOperacionCodigo": "no-llego-fecha-cobro",
    "fechaCreacion": "2026-10-01T10:00:00+00:00",
    "fechaDevolucion": "2027-01-01T10:00:00+00:00",
}
STARTUP = {
    "importe": 1000,
    "proyectoId": 11,
    "slug": "acme",
    "nombreProyecto": "Acme",
    "tipoProyectoId": "startup",
    "tipoEstadoProyectoCodigo": "financiado",
    "fechaCierre": "2025-01-29T23:00:00+00:00",
}
FILM = {
    "proyectoId": 21,
    "slug": "a-film",
    "proyectoNombre": "A Film",
    "importe": 800,
    "tipoInteres": 13.5,
    "fechaInversion": "2025-10-02T16:16:14+00:00",
    "fechaEstimadaDevolucion": "2027-10-09T12:00:00+00:00",
    "tipoEstadoRondaId": "financiado",
}
FLATS = {
    "proyectoId": 0,
    "nombre": "Flats",
    "slug": "flats",
    "importe": 2000,
    "fechaCreacion": "2026-11-25T17:35:58+00:00",
    "tipoEstadoRondaId": "financiado",
    "tipoInteres": 11,
    "plazoMeses": 24,
    "tipoInversion": "lending",
}


class Env:
    def __init__(self, db):
        self.db = db
        self.positions = PositionSQLRepository(db)
        self.transactions = TransactionSQLRepository(db)
        self.historic = HistoricSQLRepository(db)
        self.valuations = AlternativeValuationRepository(db)
        self.accounts = EntityAccountRepository(db)
        self.account_id = uuid4()
        self.reporter = MagicMock()
        with patch(
            "infrastructure.client.entity.financial.sego.sego_client.get_http_session"
        ):
            self.fetcher = SegoFetcher()
        self.sego = self.fetcher._client
        self.sego.get_wallet = AsyncMock(return_value={"importe": 12.5})
        self.sego.get_investments = AsyncMock(return_value=[INVOICE])
        self.sego.get_pending_investments = AsyncMock(return_value=[])
        self.sego.get_movements = AsyncMock(return_value=[])
        self.sego.get_creative_returns = AsyncMock(return_value=[])
        self.sego.get_real_estate_returns = AsyncMock(return_value=[])
        self.invested([STARTUP], [FILM], [FLATS])
        self.fetch = FetchFinancialDataImpl(
            position_port=self.positions,
            auto_contr_port=AsyncMock(),
            transaction_port=self.transactions,
            historic_port=self.historic,
            entity_fetchers={},
            config_port=AsyncMock(load_sections=AsyncMock(return_value=BASE_CONFIG)),
            credentials_port=AsyncMock(),
            sessions_port=AsyncMock(),
            last_fetches_port=AsyncMock(),
            crypto_asset_registry_port=AsyncMock(),
            crypto_asset_info_provider=AsyncMock(),
            transaction_handler_port=TransactionHandler(db),
            keychain_loader=AsyncMock(),
            entity_account_port=self.accounts,
            loan_calculator=AsyncMock(),
            real_estate_port=AsyncMock(),
            feature_flag_port=MagicMock(),
            fetch_pointers_port=AsyncMock(),
            transaction_label_port=AsyncMock(
                get_classifications_by_entity_account=AsyncMock(return_value={})
            ),
            transaction_labeler=AsyncMock(),
            stock_identity_port=AsyncMock(get_by_entity=AsyncMock(return_value=[])),
            error_reporter=self.reporter,
            valuation_ledger=AlternativeValuationLedger(
                self.valuations, NetworthTimelineSQLRepository(db)
            ),
        )

    def invested(self, venture=None, creative=None, real_estate=None):
        """What each section answers, or how it fails."""
        for section, answer in (
            ("venture", venture),
            ("creative", creative),
            ("real_estate", real_estate),
        ):
            if answer is not None:
                fails = isinstance(answer, Exception)
                mock = AsyncMock(
                    side_effect=answer if fails else None, return_value=answer
                )
                setattr(self.sego, f"get_{section}_investments", mock)

    async def sync(self, deep=False):
        result = await self.fetch.get_data(
            SEGO, FEATURES, self.fetcher, FetchOptions(deep=deep), self.account_id
        )
        return result.code, result.details.get("failedProducts")

    async def held(self):
        position_id = await self.positions.get_latest_real_position_id(self.account_id)
        position = await self.positions.get_by_id(position_id)
        return {
            entry.name: entry
            for product_type, product in position.products.items()
            if product_type != ProductType.ACCOUNT
            for entry in product.entries
        }

    async def movements(self):
        stored = await self.transactions.get_by_entity(SEGO.id)
        return sorted((tx.name, tx.type.value, tx.amount) for tx in stored.investment)

    async def past(self):
        entries = await self.historic.get_by_filters(
            HistoricQueryRequest(limit=100), fetch_related_txs=True
        )
        return {entry.name: entry for entry in entries.entries}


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
        EntityAccount(
            id=env.account_id, entity_id=SEGO.id, created_at=datetime.now(tzlocal())
        )
    )
    yield env
    connection.close()


ALL = {"An invoice", "Acme", "A Film", "Flats"}
PARTIAL = FetchResultCode.PARTIALLY_COMPLETED


@pytest.mark.asyncio
@pytest.mark.parametrize("deep", [False, True])
async def test_what_could_not_be_read_stays_and_the_rest_goes_on(env, deep):
    assert await env.sync() == (FetchResultCode.COMPLETED, None)
    assert set(await env.held()) == set(await env.past()) == ALL
    movements = await env.movements()

    new_film = {**FILM, "proyectoId": 22, "slug": "new", "proyectoNombre": "New Film"}
    env.sego.get_investments.return_value = [
        INVOICE,
        {**INVOICE, "nombreOperacion": "Another", "inversionOperacionId": 2},
    ]
    env.invested(
        venture=RuntimeError("venture"),
        creative=[FILM, new_film],
        real_estate=RuntimeError("real estate"),
    )

    assert await env.sync(deep) == (PARTIAL, ["ALTERNATIVE", "REAL_ESTATE_CF"])

    assert set(await env.held()) == ALL | {"New Film", "Another"}
    assert await env.movements() == sorted(
        [
            *movements,
            ("New Film", "INVESTMENT", Dezimal(800)),
            ("Another", "INVESTMENT", Dezimal(50)),
        ]
    )
    past = await env.past()
    assert set(past) == ALL | {"New Film", "Another"}
    assert all(len(entry.related_txs) == 1 for entry in past.values())
    assert env.reporter.capture_exception.call_count == 6

    env.invested(venture=[STARTUP], real_estate=[FLATS])
    assert await env.sync(deep) == (FetchResultCode.COMPLETED, None)
    assert set(await env.held()) == ALL | {"New Film", "Another"}
    assert len(await env.movements()) == len(movements) + 2


@pytest.mark.asyncio
async def test_what_ended_leaves_even_if_its_product_was_not_read_whole(env):
    await env.sync()

    env.invested(
        venture=RuntimeError("venture"),
        creative=[{**FILM, "tipoEstadoRondaId": "devuelto"}],
    )

    assert await env.sync() == (PARTIAL, ["ALTERNATIVE"])
    assert set(await env.held()) == ALL - {"A Film"}
    assert (await env.past())["A Film"].effective_maturity is not None


@pytest.mark.asyncio
async def test_the_first_sync_can_be_partial(env):
    env.invested(venture=RuntimeError("venture"))

    assert await env.sync() == (PARTIAL, ["ALTERNATIVE"])
    assert set(await env.held()) == set(await env.past()) == ALL - {"Acme"}

    env.invested(venture=[STARTUP])
    assert await env.sync() == (FetchResultCode.COMPLETED, None)
    assert set(await env.held()) == set(await env.past()) == ALL


@pytest.mark.asyncio
async def test_the_value_told_by_the_user_stays_with_what_is_kept(env):
    await env.sync()
    await env.valuations.save(
        AlternativeValuation(
            id=uuid4(),
            entity_id=SEGO.id,
            entity_account_id=env.account_id,
            asset_key="acme",
            date=date.today() - timedelta(days=5),
            value=Dezimal(1880),
            pending_amount=Dezimal(1000),
        )
    )
    env.invested(venture=RuntimeError("venture"))

    for _ in range(2):
        assert await env.sync() == (PARTIAL, ["ALTERNATIVE"])
        assert (await env.held())["Acme"].market_value == Dezimal(1880)


@pytest.mark.asyncio
async def test_failing_again_and_again_does_not_repeat_anything(env):
    await env.sync()
    movements = await env.movements()
    env.invested(
        RuntimeError("venture"), RuntimeError("creative"), RuntimeError("real estate")
    )

    for deep in (False, True, False, True):
        assert await env.sync(deep) == (PARTIAL, ["ALTERNATIVE", "REAL_ESTATE_CF"])

    assert set(await env.held()) == set(await env.past()) == ALL
    assert await env.movements() == movements
