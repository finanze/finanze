from unittest.mock import AsyncMock, patch

import pytest

from domain.dezimal import Dezimal
from domain.fetch_result import FetchOptions
from domain.global_position import ProductType
from domain.transactions import TxType
from infrastructure.client.entity.financial.sego.sego_fetcher import SegoFetcher

FACTORING_ROW = {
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
FILM_ROW = {
    "proyectoId": 21,
    "slug": "a-film",
    "proyectoNombre": "A Film",
    "importe": 800,
    "tipoInteres": 13.5,
    "fechaInversion": "2025-10-02T16:16:14+00:00",
    "fechaEstimadaDevolucion": "2027-10-09T12:00:00+00:00",
    "tipoEstadoRondaId": "financiado",
}


@pytest.fixture
def fetcher():
    with patch(
        "infrastructure.client.entity.financial.sego.sego_client.get_http_session"
    ):
        fetcher = SegoFetcher()
    client = fetcher._client
    client.get_wallet = AsyncMock(return_value={"importe": 12.5})
    client.get_investments = AsyncMock(return_value=[FACTORING_ROW])
    client.get_pending_investments = AsyncMock(return_value=[])
    client.get_venture_investments = AsyncMock(return_value=[])
    client.get_creative_investments = AsyncMock(return_value=[FILM_ROW])
    client.get_creative_returns = AsyncMock(return_value=[])
    client.get_real_estate_investments = AsyncMock(return_value=[])
    return fetcher


@pytest.mark.asyncio
async def test_position_joins_factoring_and_projects(fetcher):
    products = (await fetcher.global_position()).products

    assert set(products) == {
        ProductType.ACCOUNT,
        ProductType.FACTORING,
        ProductType.ALTERNATIVE,
    }
    [invoice] = products[ProductType.FACTORING].entries
    assert invoice.late_interest_rate is None
    assert products[ProductType.ALTERNATIVE].entries[0].amount == Dezimal(800)


@pytest.mark.asyncio
async def test_history_joins_factoring_and_projects(fetcher):
    positions = (await fetcher.historical_position()).positions

    assert set(positions) == {ProductType.FACTORING, ProductType.ALTERNATIVE}


@pytest.mark.asyncio
async def test_known_transactions_are_not_repeated(fetcher):
    first = (await fetcher.transactions(set(), FetchOptions())).investment

    assert {(tx.product_type, tx.type) for tx in first} == {
        (ProductType.FACTORING, TxType.INVESTMENT),
        (ProductType.ALTERNATIVE, TxType.INVESTMENT),
    }
    again = await fetcher.transactions(
        {tx.ref for tx in first}, FetchOptions(stored_investment_txs=first)
    )
    assert again.investment == []


@pytest.mark.asyncio
async def test_a_section_that_fails_does_not_stop_factoring(fetcher):
    fetcher._client.get_creative_investments.side_effect = RuntimeError

    position = await fetcher.global_position()
    history = await fetcher.historical_position()
    txs = await fetcher.transactions(set(), FetchOptions())

    assert set(position.products) == {ProductType.ACCOUNT, ProductType.FACTORING}
    assert set(history.positions) == {ProductType.FACTORING}
    assert [tx.product_type for tx in txs.investment] == [ProductType.FACTORING]
    for result in (position, history, txs):
        assert [u.product_type for u in result.unread] == [ProductType.ALTERNATIVE]


@pytest.mark.asyncio
async def test_factoring_that_fails_stops_the_sync(fetcher):
    fetcher._client.get_investments.side_effect = RuntimeError

    with pytest.raises(RuntimeError):
        await fetcher.global_position()
