"""What the net worth and the gains draw of the projects synced from SEGO."""

from datetime import date, timedelta
from unittest.mock import AsyncMock

import pytest

from application.use_cases.get_gains_timeline import GetGainsTimelineImpl
from application.use_cases.get_networth_timeline import GetNetworthTimelineImpl
from application.use_cases.save_alternative_valuation import (
    SaveAlternativeValuationImpl,
)
from domain.dezimal import Dezimal
from domain.fetch_result import FetchResultCode
from domain.gains_timeline import GainsAssetFilter, GainsTimelineQuery
from domain.global_position import ProductType, SaveAlternativeValuationRequest
from domain.native_entities import SEGO
from domain.networth_timeline import NetworthTimelineQuery
from infrastructure.repository.db.transaction_handler import TransactionHandler
from infrastructure.repository.gains_timeline.gains_timeline_repository import (
    GainsTimelineSQLRepository,
)
from infrastructure.repository.networth_timeline.networth_timeline_repository import (
    NetworthTimelineSQLRepository,
)
from tests.integration.use_cases import test_partial_products_sync as sego
from tests.integration.use_cases.test_partial_products_sync import env  # noqa: F401

D = Dezimal
ALTERNATIVE = ProductType.ALTERNATIVE
REAL_ESTATE = ProductType.REAL_ESTATE_CF


def _ago(days):
    return date.today() - timedelta(days=days)


def _moment(days_ago):
    return f"{_ago(days_ago)}T10:00:00+00:00"


# worth 1,000, 800 and 2,000, and all of them older than the first sync
STARTUP = {**sego.STARTUP, "fechaCierre": _moment(650)}
FILM = {
    **sego.FILM,
    "fechaInversion": _moment(450),
    "fechaEstimadaDevolucion": _moment(-300),
}
FLATS = {**sego.FLATS, "fechaCreacion": _moment(400)}
OLD_FILM = {
    **sego.FILM,
    "proyectoId": 9,
    "slug": "old-film",
    "proyectoNombre": "Old Film",
    "importe": 500,
    "fechaInversion": _moment(1400),
    "fechaEstimadaDevolucion": _moment(1000),
    "tipoEstadoRondaId": "devuelto",
}


class Charts:
    def __init__(self, env):  # noqa: F811
        self.env = env
        self.returns = {9: self._paid(1000, principal=500, interest=50)}

        async def returns_of(project_id):
            return self.returns.get(project_id, [])

        env.sego.get_creative_returns = AsyncMock(side_effect=returns_of)
        env.invested([STARTUP], [OLD_FILM, FILM], [FLATS])

    @staticmethod
    def _paid(days_ago, principal, interest):
        return [
            {
                "importe": amount,
                "fechaDevolucion": _moment(days_ago),
                "isDevolucionPrincipal": is_principal,
            }
            for amount, is_principal in ((principal, True), (interest, False))
        ]

    def film_paid(self, days_ago, principal, interest):
        self.returns[FILM["proyectoId"]] = self._paid(days_ago, principal, interest)

    async def sync(self, days_ago):
        code, _ = await self.env.sync()
        position_id = await self.env.positions.get_latest_real_position_id(
            self.env.account_id
        )
        async with self.env.db.tx() as cursor:
            await cursor.execute(
                "UPDATE global_positions SET date = ? WHERE id = ?",
                (_moment(days_ago), str(position_id)),
            )
        return code

    async def value_startup(self, days_ago, value):
        env = self.env  # noqa: F811
        await SaveAlternativeValuationImpl(
            env.valuations,
            env.fetch._valuation_ledger,
            env.positions,
            AsyncMock(get_last_import_records=AsyncMock(return_value=[])),
            AsyncMock(),
            TransactionHandler(env.db),
        ).execute(
            SaveAlternativeValuationRequest(
                entity_id=SEGO.id,
                entity_account_id=env.account_id,
                key=STARTUP["slug"],
                date=_ago(days_ago),
                value=D(value),
            )
        )

    async def networth(self, product_type, days_ago):
        timeline = await GetNetworthTimelineImpl(
            NetworthTimelineSQLRepository(self.env.db), *self._ports(real_estate=True)
        ).execute(NetworthTimelineQuery())
        point = self._last(timeline.points, days_ago)
        return point and point.breakdown.get(product_type.value)

    async def gains(self, product_type, days_ago):
        """What is held and what was earned until then, or nothing if the chart
        starts later."""
        timeline = await GetGainsTimelineImpl(
            GainsTimelineSQLRepository(self.env.db), *self._ports()
        ).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=product_type)],
                entities=[SEGO.id],
            )
        )
        assert timeline.warnings == []
        point = self._last(timeline.points, days_ago)
        return point and (point.metrics.value, point.metrics.gain)

    @staticmethod
    def _last(points, days_ago):
        return max(
            (point for point in points if point.date <= _ago(days_ago)),
            key=lambda point: point.date,
            default=None,
        )

    @staticmethod
    def _ports(real_estate=False):
        properties = [AsyncMock(get_all=AsyncMock(return_value=[]))]
        return (
            AsyncMock(get=AsyncMock(return_value={"EUR": {}})),
            AsyncMock(get_disabled_entities=AsyncMock(return_value=[])),
            *(properties if real_estate else []),
            AsyncMock(),
        )


@pytest.fixture
def charts(env):  # noqa: F811
    return Charts(env)


# 50 of interest from before the first sync, less the 19% withheld
EARNED_BEFORE = D("40.50")


@pytest.mark.asyncio
async def test_old_projects_of_who_already_synced_do_not_look_like_a_gain(charts):
    charts.env.invested([], [], [])
    for days_ago in (700, 500, 100, 10):
        await charts.sync(days_ago)
    charts.film_paid(60, principal=300, interest=40)
    charts.env.invested([STARTUP], [OLD_FILM, FILM], [FLATS])
    await charts.sync(1)

    for product_type in (ALTERNATIVE, REAL_ESTATE):
        assert await charts.networth(product_type, 10) is None
        assert await charts.gains(product_type, 2) is None
    assert await charts.networth(ALTERNATIVE, 1) == D(1500)
    assert await charts.networth(REAL_ESTATE, 1) == D(2000)
    assert await charts.gains(ALTERNATIVE, 1) == (
        D(1500),
        EARNED_BEFORE + D("32.40"),
    )
    assert await charts.gains(REAL_ESTATE, 1) == (D(2000), D(0))


@pytest.mark.asyncio
async def test_money_put_in_between_two_syncs_is_not_a_loss_meanwhile(charts):
    new_film = {
        **FILM,
        "proyectoId": 22,
        "slug": "new-film",
        "proyectoNombre": "New Film",
        "fechaInversion": _moment(55),
    }
    await charts.sync(90)
    charts.env.invested(creative=[OLD_FILM, FILM, new_film])
    await charts.sync(50)

    assert await charts.gains(ALTERNATIVE, 52) == (D(1800), EARNED_BEFORE)
    assert await charts.gains(ALTERNATIVE, 50) == (D(2600), EARNED_BEFORE)
    assert await charts.networth(ALTERNATIVE, 50) == D(2600)


@pytest.mark.asyncio
async def test_a_value_shows_from_the_first_sync_after_its_day(charts):
    await charts.sync(90)
    await charts.sync(50)
    await charts.value_startup(60, 1880)

    assert await charts.networth(ALTERNATIVE, 51) == D(1800)
    assert await charts.gains(ALTERNATIVE, 51) == (D(1800), EARNED_BEFORE)
    assert await charts.networth(ALTERNATIVE, 50) == D(2680)
    assert await charts.gains(ALTERNATIVE, 50) == (D(2680), EARNED_BEFORE + D(880))


@pytest.mark.asyncio
async def test_a_loan_paid_back_leaves_what_it_earned(charts):
    await charts.sync(90)
    charts.film_paid(30, principal=800, interest=108)
    charts.env.invested(creative=[OLD_FILM, {**FILM, "tipoEstadoRondaId": "devuelto"}])
    await charts.sync(25)

    assert await charts.networth(ALTERNATIVE, 25) == D(1000)
    assert await charts.gains(ALTERNATIVE, 25) == (
        D(1000),
        EARNED_BEFORE + D("87.48"),
    )


@pytest.mark.asyncio
async def test_a_partial_sync_does_not_move_the_charts(charts):
    await charts.sync(90)
    await charts.value_startup(80, 1880)
    await charts.sync(50)
    charts.env.invested(*(RuntimeError("down") for _ in range(3)))
    assert await charts.sync(15) == FetchResultCode.PARTIALLY_COMPLETED

    for days_ago in (50, 15):
        assert await charts.networth(ALTERNATIVE, days_ago) == D(2680)
        assert await charts.networth(REAL_ESTATE, days_ago) == D(2000)
        assert await charts.gains(ALTERNATIVE, days_ago) == (
            D(2680),
            EARNED_BEFORE + D(880),
        )
        assert await charts.gains(REAL_ESTATE, days_ago) == (D(2000), D(0))


@pytest.mark.asyncio
async def test_a_lost_stake_counts_as_lost_from_the_day_sego_tells(charts):
    await charts.sync(90)
    charts.env.sego.get_venture_investment = AsyncMock(
        return_value={"ultimaActualizacion": _moment(8)}
    )
    charts.env.invested(
        venture=[{**STARTUP, "tipoEstadoProyectoFinanciadoId": "fallida"}]
    )
    await charts.sync(5)

    assert await charts.gains(ALTERNATIVE, 9) == (D(1800), EARNED_BEFORE)
    assert await charts.gains(ALTERNATIVE, 8) == (D(800), EARNED_BEFORE - D(1000))
    # the net worth only knows what each sync found
    assert await charts.networth(ALTERNATIVE, 6) == D(1800)
    assert await charts.networth(ALTERNATIVE, 5) == D(800)
