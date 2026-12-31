from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from domain.dezimal import Dezimal
from domain.fetch_result import FetchOptions
from domain.global_position import (
    AlternativeCategory,
    AlternativeInterestPayment,
    AlternativeState,
    AlternativeStructure,
    ProductType,
)
from domain.transactions import TxType
from infrastructure.client.entity.financial.sego.sego_projects import SegoProjects

VENTURE_ROW = {
    "importe": 1000.0,
    "proyectoId": 11,
    "slug": "acme-robots",
    "nombreProyecto": "Acme Robots",
    "tipoProyectoId": "startup",
    "tipoEstadoProyectoCodigo": "financiado",
    "tipoEstadoProyectoFinanciadoId": "activa",
    "fechaCierre": "2025-01-29T23:00:00+00:00",
    "postMoney": None,
    "preMoney": None,
    "hasIncentivosFiscales": True,
    "tipoInteres": None,
    "plazoPrestamo": None,
    "fechaInicioPrestamo": None,
    "fechaVencimiento": None,
    "tipoPagoInteresesNombre": None,
    "tipoInteresesGanancias": None,
}
LOAN_ROW = {
    **VENTURE_ROW,
    "importe": 500.0,
    "proyectoId": 12,
    "slug": "acme-loan",
    "nombreProyecto": "Acme Loan",
    "tipoProyectoId": "prestamo",
    "hasIncentivosFiscales": False,
    "tipoInteres": 9.5,
    "plazoPrestamo": 24,
    "fechaInicioPrestamo": "2025-02-10T12:00:00+00:00",
    "tipoPagoInteresesNombre": "Pago trimestral",
    "tipoInteresesGanancias": "fijo-variable",
}
CREATIVE_ROW = {
    "proyectoId": 21,
    "slug": "a-film",
    "proyectoNombre": "A Film",
    "importe": 800.0,
    "plazoMeses": "12",
    "tipoInteres": 13.5,
    "fechaEstimadaDevolucion": "2027-10-09T12:00:00+00:00",
    "fechaInicioPrestamo": "2025-10-09T12:00:00+00:00",
    "fechaInversion": "2025-10-02T16:16:14.2166667+00:00",
    "tipoEstadoPagoId": "invertida",
    "tipoEstadoRondaId": "financiado",
}
REAL_ESTATE_ROW = {
    "proyectoId": 0,
    "nombre": "Harbour Flats",
    "slug": "harbour-flats",
    "importe": 2000.0,
    "fechaCreacion": "2025-11-25T17:35:58.5266667+00:00",
    "tipoEstadoPagoId": "invertida",
    "tipoEstadoRondaId": "financiado",
    "tipoInteres": 11.0,
    "plazoMeses": 24,
    "tipoInversion": "lending",
}


def _movement(project, kind, amount, moment, **changes):
    return {
        "amount": amount,
        "plataforma": "SEGO Real Estate",
        "tag": f"v:1;inversorId:0;operacion:{project};type:{kind};date:{moment}",
        "resultCode": "000000",
        **changes,
    }


def _client(
    venture=(),
    creative=(),
    real_estate=(),
    detail=None,
    repayments=(),
    interests=(),
    creative_returns=(),
    old_real_estate=(),
    movements=(),
):
    client = MagicMock()
    client.get_venture_investments = AsyncMock(return_value=list(venture))
    client.get_creative_investments = AsyncMock(return_value=list(creative))
    client.get_real_estate_investments = AsyncMock(return_value=list(real_estate))
    client.get_venture_investment = AsyncMock(return_value=detail or {})
    client.get_venture_repayments = AsyncMock(return_value=list(repayments))
    client.get_venture_interests = AsyncMock(return_value=list(interests))
    client.get_creative_returns = AsyncMock(return_value=list(creative_returns))
    client.get_real_estate_returns = AsyncMock(return_value=list(old_real_estate))
    client.get_movements = AsyncMock(return_value=list(movements))
    return client


async def _held(client):
    held = await SegoProjects(client).held()
    assert held.unread == []
    return held.positions


async def _history(client):
    history = await SegoProjects(client).history()
    assert history.unread == []
    return history.positions


async def _alternatives(client):
    products = (await _held(client)).get(ProductType.ALTERNATIVE)
    return products.entries if products else []


async def _txs(client, registered=(), stored=()):
    result = await SegoProjects(client).transactions(
        set(registered), FetchOptions(stored_investment_txs=list(stored))
    )
    assert result.incomplete is False
    assert result.unread == []
    return result.investment


def _http_error(status):
    request = httpx.Request("GET", "https://api.segofinance.com")
    return httpx.HTTPStatusError(
        str(status), request=request, response=httpx.Response(status)
    )


class TestHeld:
    @pytest.mark.asyncio
    async def test_nothing_invested_adds_no_products_nor_requests(self):
        client = _client()

        assert await _held(client) == {}
        client.get_movements.assert_not_awaited()
        client.get_real_estate_returns.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_startup_is_a_stake_worth_what_was_paid(self):
        client = _client(venture=[VENTURE_ROW])

        [stake] = await _alternatives(client)

        assert stake.name == "Acme Robots"
        assert stake.key == "acme-robots"
        assert stake.structure == AlternativeStructure.EQUITY
        assert stake.category == AlternativeCategory.STARTUP
        assert stake.state == AlternativeState.ACTIVE
        assert stake.amount == stake.pending_amount == Dezimal(1000)
        assert stake.interest_rate is None
        assert stake.maturity is None
        assert stake.info.tax_relief is True
        assert stake.start == datetime(2025, 1, 29, 23, tzinfo=timezone.utc)
        client.get_venture_investment.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_company_worth_is_only_informative(self):
        row = {**VENTURE_ROW, "preMoney": 2_000_000, "postMoney": 3_000_000}

        [stake] = await _alternatives(_client(venture=[row]))

        assert stake.info.entry_company_value == Dezimal(2_000_000)
        assert stake.info.company_value == Dezimal(3_000_000)
        assert stake.market_value == Dezimal(1000)

    @pytest.mark.asyncio
    async def test_venture_loan(self):
        repaid = {"importe": 100, "fechaDevolucion": "2025-08-01T10:00:00+00:00"}

        [loan] = await _alternatives(_client(venture=[LOAN_ROW], repayments=[repaid]))

        assert loan.structure == AlternativeStructure.LENDING
        assert loan.interest_rate == Dezimal("0.095")
        assert loan.maturity == date(2027, 2, 10)
        assert loan.amount == Dezimal(500)
        assert loan.pending_amount == Dezimal(400)
        assert loan.info.interest_payment == AlternativeInterestPayment.QUARTERLY
        assert loan.info.variable_interest is True

    @pytest.mark.asyncio
    async def test_creative_loan(self):
        [loan] = await _alternatives(_client(creative=[CREATIVE_ROW]))

        assert loan.category == AlternativeCategory.AUDIOVISUAL
        assert loan.structure == AlternativeStructure.LENDING
        assert loan.interest_rate == Dezimal("0.135")
        assert loan.maturity == date(2027, 10, 9)
        assert loan.last_invest_date.date() == date(2025, 10, 2)

    @pytest.mark.asyncio
    async def test_real_estate_goes_to_its_own_product(self):
        returned = _movement(
            "Harbour Flats", "devolucion-importe", "500,00 €", "01/03/2026 10:00:00"
        )
        client = _client(real_estate=[REAL_ESTATE_ROW], movements=[returned])

        products = await _held(client)

        assert list(products) == [ProductType.REAL_ESTATE_CF]
        [project] = products[ProductType.REAL_ESTATE_CF].entries
        assert project.name == "Harbour Flats"
        assert project.amount == Dezimal(2000)
        assert project.pending_amount == Dezimal(1500)
        assert project.interest_rate == Dezimal("0.11")
        assert project.maturity == date(2027, 11, 25)
        assert project.type == project.business_type == "LENDING"
        assert project.state == "IN_PROGRESS"

    @pytest.mark.asyncio
    async def test_real_estate_equity(self):
        row = {**REAL_ESTATE_ROW, "tipoInversion": "Equity"}

        products = await _held(_client(real_estate=[row]))

        [project] = products[ProductType.REAL_ESTATE_CF].entries
        assert project.business_type == "EQUITY"
        assert project.interest_rate == Dezimal(0)

    @pytest.mark.asyncio
    async def test_purchases_of_the_same_project_are_joined(self):
        later = {
            **CREATIVE_ROW,
            "importe": 200.0,
            "fechaInversion": "2025-10-05T10:00:00+00:00",
        }

        [loan] = await _alternatives(_client(creative=[later, CREATIVE_ROW]))

        assert loan.amount == Dezimal(1000)
        assert loan.last_invest_date.date() == date(2025, 10, 5)

    @pytest.mark.asyncio
    async def test_two_rounds_of_a_company_keep_different_names(self):
        second = {**VENTURE_ROW, "proyectoId": 99, "slug": "acme-robots-2"}

        stakes = await _alternatives(_client(venture=[second, VENTURE_ROW]))

        assert {stake.key: stake.name for stake in stakes} == {
            "acme-robots": "Acme Robots",
            "acme-robots-2": "Acme Robots (2)",
        }

    @pytest.mark.asyncio
    async def test_reservations_and_empty_amounts_are_not_investments(self):
        rows = [
            {**CREATIVE_ROW, "tipoEstadoPagoId": "reserva"},
            {**CREATIVE_ROW, "slug": "zero", "importe": 0},
        ]

        assert await _alternatives(_client(creative=rows)) == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize("state", [None, "something-new"])
    async def test_unknown_states_are_still_held(self, state):
        row = {**CREATIVE_ROW, "tipoEstadoRondaId": state}

        [loan] = await _alternatives(_client(creative=[row]))

        assert loan.state == AlternativeState.ACTIVE

    @pytest.mark.asyncio
    async def test_unknown_stake_state_is_still_held(self):
        row = {**VENTURE_ROW, "tipoEstadoProyectoFinanciadoId": "something-new"}

        [stake] = await _alternatives(_client(venture=[row]))

        assert stake.state == AlternativeState.ACTIVE

    @pytest.mark.asyncio
    @pytest.mark.parametrize("state", ["devuelto", "sin-exito", "no-financiado"])
    async def test_ended_projects_are_not_held(self, state):
        client = _client(
            venture=[{**VENTURE_ROW, "tipoEstadoProyectoCodigo": state}],
            creative=[{**CREATIVE_ROW, "tipoEstadoRondaId": state}],
            real_estate=[{**REAL_ESTATE_ROW, "tipoEstadoRondaId": state}],
        )

        assert await _held(client) == {}

    @pytest.mark.asyncio
    async def test_open_round_takes_the_day_of_its_payment(self):
        row = {
            **VENTURE_ROW,
            "tipoEstadoProyectoCodigo": "ronda-abierta",
            "fechaCierre": (
                datetime.now(timezone.utc) + timedelta(days=30)
            ).isoformat(),
        }
        paid = _movement(
            "Acme Robots",
            "pago",
            "- 1.000,00 €",
            "05/12/2026 10:00:00",
            plataforma="SEGO Venture",
        )

        [stake] = await _alternatives(_client(venture=[row], movements=[paid]))

        assert stake.state == AlternativeState.FUNDING
        assert stake.start.replace(tzinfo=None) == datetime(2026, 12, 5, 10)


class TestDivestment:
    @pytest.mark.asyncio
    async def test_sold_stake_without_a_declared_amount_is_still_held(self):
        row = {**VENTURE_ROW, "tipoEstadoProyectoFinanciadoId": "vendida"}
        client = _client(venture=[row])
        client.get_venture_investment.side_effect = _http_error(404)

        [stake] = await _alternatives(client)

        assert stake.state == AlternativeState.SOLD
        assert stake.pending_amount == Dezimal(1000)
        assert await _txs(client, stored=[]) != []
        assert all(tx.type == TxType.INVESTMENT for tx in await _txs(client))

    @pytest.mark.asyncio
    async def test_a_broken_detail_is_not_taken_as_undeclared(self):
        row = {**VENTURE_ROW, "tipoEstadoProyectoFinanciadoId": "vendida"}
        client = _client(venture=[row])
        client.get_venture_investment.side_effect = _http_error(500)

        held = await SegoProjects(client).held()

        assert held.positions == {}
        [unread] = held.unread
        assert unread.product_type == ProductType.ALTERNATIVE
        assert unread.read == set()
        assert isinstance(unread.error, httpx.HTTPStatusError)

    @pytest.mark.asyncio
    async def test_partial_sale(self):
        row = {**VENTURE_ROW, "tipoEstadoProyectoFinanciadoId": "venta-parcial"}
        client = _client(
            venture=[row],
            detail={
                "desinvertido": 300,
                "tipoDesinversion": "PARCIAL",
                "ultimaActualizacion": "2026-05-04T10:00:00+00:00",
            },
        )

        [stake] = await _alternatives(client)
        txs = await _txs(client)

        assert stake.state == AlternativeState.PARTIALLY_SOLD
        assert stake.pending_amount == Dezimal(700)
        assert [(tx.type, tx.amount) for tx in txs] == [
            (TxType.INVESTMENT, Dezimal(1000)),
            (TxType.SELL, Dezimal(300)),
        ]

    @pytest.mark.asyncio
    async def test_total_sale_leaves_the_position(self):
        row = {**VENTURE_ROW, "tipoEstadoProyectoFinanciadoId": "vendida"}
        client = _client(
            venture=[row],
            detail={
                "desinvertido": 2500,
                "tipoDesinversion": "TOTAL",
                "ultimaActualizacion": "2026-05-04T10:00:00+00:00",
            },
        )

        assert await _alternatives(client) == []
        [stake] = (await _history(client))[ProductType.ALTERNATIVE].entries
        assert stake.state == AlternativeState.SOLD
        assert stake.ended == datetime(2026, 5, 4, 10, tzinfo=timezone.utc)
        assert stake.pending_amount == Dezimal(0)
        sale = (await _txs(client))[-1]
        assert (sale.type, sale.amount) == (TxType.SELL, Dezimal(2500))
        assert sale.date == stake.ended

    @pytest.mark.asyncio
    async def test_sale_is_only_registered_once(self):
        row = {**VENTURE_ROW, "tipoEstadoProyectoFinanciadoId": "vendida"}
        client = _client(
            venture=[row], detail={"desinvertido": 2500, "tipoDesinversion": "TOTAL"}
        )
        stored = await _txs(client)

        assert await _txs(client, {tx.ref for tx in stored}, stored) == []

    @pytest.mark.asyncio
    async def test_failed_company(self):
        row = {**VENTURE_ROW, "tipoEstadoProyectoFinanciadoId": "fallida"}
        client = _client(venture=[row])

        assert await _alternatives(client) == []
        [stake] = (await _history(client))[ProductType.ALTERNATIVE].entries
        assert stake.state == AlternativeState.FAILED
        assert stake.ended is not None
        assert [tx.type for tx in await _txs(client)] == [TxType.INVESTMENT]


class TestTransactions:
    @pytest.mark.asyncio
    async def test_venture_loan_payments_with_the_taxes_of_the_wallet(self):
        client = _client(
            venture=[LOAN_ROW],
            interests=[
                {"importe": 20, "fechaDevolucion": "2026-05-10T10:00:00+00:00"},
                # not paid yet
                {"importe": 0, "fechaDevolucion": "2026-08-10T10:00:00+00:00"},
                {"importe": None, "fechaDevolucion": None},
                # being corrected
                {
                    "importe": 15,
                    "fechaDevolucion": "2026-07-10T10:00:00+00:00",
                    "hasTicketsPendientes": True,
                },
            ],
            movements=[
                _movement(
                    "Acme Loan",
                    "pago-retencion-inversor",
                    "- 3,80 €",
                    "11/05/2026 09:00:00",
                    plataforma="SEGO Venture",
                )
            ],
        )

        investment, interest = await _txs(client)

        assert investment.type == TxType.INVESTMENT
        assert investment.product_type == ProductType.ALTERNATIVE
        assert interest.type == TxType.INTEREST
        assert interest.amount == Dezimal(20)
        assert interest.retentions == Dezimal("3.80")
        assert interest.net_amount == Dezimal("16.20")
        assert interest.retentions_estimated is False

    @pytest.mark.asyncio
    async def test_taxes_are_estimated_when_the_wallet_forgot_them(self):
        client = _client(
            creative=[CREATIVE_ROW],
            creative_returns=[
                {
                    "importe": 100,
                    "fechaDevolucion": "2026-10-09T10:00:00+00:00",
                    "isDevolucionPrincipal": False,
                }
            ],
        )

        interest = (await _txs(client))[-1]

        assert interest.retentions == Dezimal(19)
        assert interest.net_amount == Dezimal(81)
        assert interest.retentions_estimated is True

    @pytest.mark.asyncio
    async def test_returned_project_without_payments_gives_its_principal_back(self):
        row = {
            **CREATIVE_ROW,
            "tipoEstadoRondaId": "devuelto",
            "fechaEstimadaDevolucion": "2026-10-09T12:00:00+00:00",
        }

        investment, repayment = await _txs(_client(creative=[row]))

        assert investment.type == TxType.INVESTMENT
        assert (repayment.type, repayment.amount) == (TxType.REPAYMENT, Dezimal(800))
        assert repayment.date.date() == date(2026, 10, 9)

    @pytest.mark.asyncio
    async def test_never_repays_more_than_what_was_put_in(self):
        returns = [
            {
                "importe": 500,
                "fechaDevolucion": f"2026-0{month}-09T10:00:00+00:00",
                "isDevolucionPrincipal": True,
            }
            for month in (3, 4, 5)
        ]
        client = _client(creative=[CREATIVE_ROW], creative_returns=returns)

        txs = await _txs(client)

        assert [tx.amount for tx in txs if tx.type == TxType.REPAYMENT] == [
            Dezimal(500),
            Dezimal(300),
        ]

    @pytest.mark.asyncio
    async def test_a_second_sync_adds_only_what_is_new(self):
        first = [
            {
                "importe": 100,
                "fechaDevolucion": "2026-03-09T10:00:00+00:00",
                "isDevolucionPrincipal": True,
            }
        ]
        stored = await _txs(
            _client(creative=[CREATIVE_ROW], creative_returns=first), stored=[]
        )
        second = [
            *first,
            {
                "importe": 200,
                "fechaDevolucion": "2026-06-09T10:00:00+00:00",
                "isDevolucionPrincipal": True,
            },
        ]
        more = {
            **CREATIVE_ROW,
            "importe": 50,
            "fechaInversion": "2025-10-08T10:00:00+00:00",
        }

        new = await _txs(
            _client(creative=[CREATIVE_ROW, more], creative_returns=second),
            {tx.ref for tx in stored},
            stored,
        )

        assert [(tx.type, tx.amount) for tx in new] == [
            (TxType.INVESTMENT, Dezimal(50)),
            (TxType.REPAYMENT, Dezimal(200)),
        ]

    @pytest.mark.asyncio
    async def test_cancelled_round_gives_the_money_back_once(self):
        stored = await _txs(
            _client(creative=[{**CREATIVE_ROW, "tipoEstadoRondaId": "ronda-abierta"}])
        )
        cancelled = _client(
            creative=[{**CREATIVE_ROW, "tipoEstadoRondaId": "sin-exito"}]
        )

        refund = await _txs(cancelled, {tx.ref for tx in stored}, stored)

        assert [(tx.type, tx.amount) for tx in refund] == [
            (TxType.REPAYMENT, Dezimal(800))
        ]
        known = [*stored, *refund]
        assert await _txs(cancelled, {tx.ref for tx in known}, known) == []

    @pytest.mark.asyncio
    async def test_round_cancelled_before_the_first_sync_leaves_no_trace(self):
        client = _client(creative=[{**CREATIVE_ROW, "tipoEstadoRondaId": "sin-exito"}])

        assert await _txs(client) == []
        assert await _history(client) == {}

    @pytest.mark.asyncio
    async def test_real_estate_payments_come_from_the_wallet(self):
        client = _client(
            real_estate=[REAL_ESTATE_ROW],
            movements=[
                _movement(
                    "Harbour  flats", "ganancias", "110,00 €", "10/05/2026 10:00:00"
                ),
                _movement(
                    "Harbour Flats",
                    "pago-retencion-inversor",
                    "- 20,90 €",
                    "10/05/2026 10:00:01",
                ),
                _movement("Another", "ganancias", "7,00 €", "10/05/2026 10:00:00"),
                _movement(
                    "Harbour Flats",
                    "ganancias",
                    "7,00 €",
                    "10/05/2026 10:00:00",
                    plataforma="SEGO Factoring",
                ),
                _movement(
                    "Harbour Flats",
                    "ganancias",
                    "9,00 €",
                    "10/05/2026 10:00:00",
                    resultCode="000101",
                ),
                {"amount": "1,00 €", "tag": None},
            ],
        )

        investment, interest = await _txs(client)

        assert investment.product_type == ProductType.REAL_ESTATE_CF
        assert interest.amount == Dezimal(110)
        assert interest.retentions == Dezimal("20.90")
        client.get_real_estate_returns.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_old_real_estate_returns_come_from_the_previous_list(self):
        row = {**REAL_ESTATE_ROW, "tipoEstadoRondaId": "devuelto"}
        old = {
            **row,
            "fechaDevolucion": "2024-06-01T10:00:00+00:00",
            "rendimiento": "1.220,50 €",
        }
        client = _client(
            real_estate=[row], old_real_estate=[{**old, "slug": "other"}, old]
        )

        txs = await _txs(client)

        assert [(tx.type, tx.amount) for tx in txs] == [
            (TxType.INVESTMENT, Dezimal(2000)),
            (TxType.REPAYMENT, Dezimal(2000)),
            (TxType.INTEREST, Dezimal("1220.50")),
        ]
        assert txs[-1].retentions_estimated is True
        assert await _txs(client, {tx.ref for tx in txs}, txs) == []

    @pytest.mark.asyncio
    async def test_a_full_read_keeps_the_payments_the_wallet_forgot(self):
        held = {**REAL_ESTATE_ROW, "fechaCreacion": "2025-01-25T17:35:58+00:00"}
        returned = {
            **REAL_ESTATE_ROW,
            "nombre": "Old Flats",
            "slug": "old-flats",
            "tipoEstadoRondaId": "devuelto",
        }
        client = _client(real_estate=[held, returned], old_real_estate=[returned])

        result = await SegoProjects(client).transactions(set(), FetchOptions(deep=True))

        assert result.incomplete is True
        assert [tx.type for tx in result.investment] == [TxType.INVESTMENT] * 2
        client.get_real_estate_returns.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_reads_the_whole_wallet(self):
        page = [_movement("Other", "ganancias", "1,00 €", "10/05/2026 10:00:00")] * 100
        client = _client(real_estate=[REAL_ESTATE_ROW])
        client.get_movements = AsyncMock(
            side_effect=lambda number: page if number == 1 else []
        )

        await _txs(client)

        assert client.get_movements.await_args_list[-1].args == (2,)


class TestHistory:
    @pytest.mark.asyncio
    async def test_returned_loan_ended_and_held_one_did_not(self):
        returned = {
            **CREATIVE_ROW,
            "slug": "old-film",
            "proyectoNombre": "Old Film",
            "tipoEstadoRondaId": "devuelto",
            "fechaEstimadaDevolucion": "2026-10-09T12:00:00+00:00",
        }

        history = await _history(_client(creative=[CREATIVE_ROW, returned]))

        ended = {e.name: e.ended for e in history[ProductType.ALTERNATIVE].entries}
        assert ended["A Film"] is None
        assert ended["Old Film"].date() == date(2026, 10, 9)


SECTIONS = {
    "venture": ("Acme Loan", ProductType.ALTERNATIVE),
    "creative": ("A Film", ProductType.ALTERNATIVE),
    "real_estate": ("Harbour Flats", ProductType.REAL_ESTATE_CF),
}


class TestUnread:
    @staticmethod
    def _all_sections(**changes):
        return _client(
            **{
                "venture": [LOAN_ROW],
                "creative": [CREATIVE_ROW],
                "real_estate": [REAL_ESTATE_ROW],
                **changes,
            }
        )

    @staticmethod
    def _names(positions):
        return {
            entry.name for product in positions.values() for entry in product.entries
        }

    @pytest.mark.asyncio
    @pytest.mark.parametrize("failing", SECTIONS)
    @pytest.mark.parametrize("answer", [_http_error(500), None])
    async def test_a_section_that_fails_does_not_stop_the_others(self, failing, answer):
        client = self._all_sections()
        setattr(
            client,
            f"get_{failing}_investments",
            AsyncMock(side_effect=answer, return_value=["unexpected"]),
        )
        missing, product_type = SECTIONS[failing]
        others = {name for name, _ in SECTIONS.values()} - {missing}
        same_product = {
            name for name, product in SECTIONS.values() if product == product_type
        } - {missing}
        projects = SegoProjects(client)

        held = await projects.held()
        history = await projects.history()
        txs = await projects.transactions(set(), FetchOptions())

        assert self._names(held.positions) == others
        assert self._names(history.positions) == others
        assert {tx.name for tx in txs.investment} == others
        for result in (held, history, txs):
            [unread] = result.unread
            assert unread.product_type == product_type
            assert unread.read == same_product

    @pytest.mark.asyncio
    async def test_every_section_can_fail(self):
        client = _client()
        for section in SECTIONS:
            setattr(
                client,
                f"get_{section}_investments",
                AsyncMock(side_effect=_http_error(503)),
            )

        held = await SegoProjects(client).held()

        assert held.positions == {}
        assert {unread.product_type for unread in held.unread} == {
            ProductType.ALTERNATIVE,
            ProductType.REAL_ESTATE_CF,
        }

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "changes",
        [
            {"fechaInversion": "yesterday"},
            {"importe": "1-2"},
            {"importe": None},
            {"slug": None},
            {"proyectoNombre": None},
            {"plazoMeses": [], "fechaEstimadaDevolucion": 7},
        ],
    )
    async def test_an_unreadable_project_does_not_hide_the_rest(self, changes):
        other = {**CREATIVE_ROW, "slug": "other", "proyectoNombre": "Other", **changes}

        held = await SegoProjects(_client(creative=[other, CREATIVE_ROW])).held()

        assert self._names(held.positions) == {"A Film"}
        [unread] = held.unread
        assert unread.read == {"A Film"}

    @pytest.mark.asyncio
    async def test_a_project_without_an_id_that_makes_sense_fails_with_its_section(
        self,
    ):
        client = self._all_sections(creative=[{**CREATIVE_ROW, "proyectoId": "x"}])

        held = await SegoProjects(client).held()

        assert self._names(held.positions) == {"Acme Loan", "Harbour Flats"}
        assert [unread.read for unread in held.unread] == [{"Acme Loan"}]

    @pytest.mark.asyncio
    async def test_names_do_not_change_when_a_namesake_is_unreadable(self):
        first = {**VENTURE_ROW, "proyectoId": 5, "slug": "acme-1", "fechaCierre": "?"}

        held = await SegoProjects(_client(venture=[VENTURE_ROW, first])).held()

        assert self._names(held.positions) == {"Acme Robots (2)"}
        assert [unread.read for unread in held.unread] == [{"Acme Robots (2)"}]

    @pytest.mark.asyncio
    async def test_a_purchase_that_cannot_be_read_leaves_out_its_project(self):
        broken = {**CREATIVE_ROW, "fechaInversion": "yesterday"}

        for rows in ([CREATIVE_ROW, broken], [broken, CREATIVE_ROW]):
            held = await SegoProjects(_client(creative=rows)).held()

            assert held.positions == {}
            assert [unread.read for unread in held.unread] == [set()]

    @pytest.mark.asyncio
    async def test_payments_that_fail_leave_out_only_their_project(self):
        other = {
            **CREATIVE_ROW,
            "proyectoId": 22,
            "slug": "other",
            "proyectoNombre": "Other",
        }
        client = self._all_sections(creative=[CREATIVE_ROW, other])
        client.get_creative_returns.side_effect = [_http_error(500), []] * 2

        held = await SegoProjects(client).held()
        txs = await SegoProjects(client).transactions(set(), FetchOptions())

        read = {"Acme Loan", "Harbour Flats", "Other"}
        assert self._names(held.positions) == read
        assert {tx.name for tx in txs.investment} == read
        for result in (held, txs):
            assert [unread.read for unread in result.unread] == [{"Acme Loan", "Other"}]

    @pytest.mark.asyncio
    async def test_ended_projects_count_as_read(self):
        client = self._all_sections(
            creative=[{**CREATIVE_ROW, "tipoEstadoRondaId": "devuelto"}]
        )
        client.get_venture_investments.side_effect = _http_error(500)

        held = await SegoProjects(client).held()

        assert self._names(held.positions) == {"Harbour Flats"}
        assert [unread.read for unread in held.unread] == [{"A Film"}]

    @pytest.mark.asyncio
    async def test_a_wallet_that_fails_leaves_out_what_needs_it(self):
        client = self._all_sections()
        client.get_movements.side_effect = _http_error(500)

        held = await SegoProjects(client).held()

        assert self._names(held.positions) == {"Acme Loan", "A Film"}
        assert [unread.product_type for unread in held.unread] == [
            ProductType.REAL_ESTATE_CF
        ]
