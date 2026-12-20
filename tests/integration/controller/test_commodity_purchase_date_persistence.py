from datetime import date
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from application.use_cases.save_commodities import SaveCommoditiesImpl
from application.use_cases.update_tracked_quotes import UpdateTrackedQuotesImpl
from domain.commodity import (
    CommodityRegister,
    CommodityType,
    UpdateCommodityPosition,
    WeightUnit,
)
from domain.dezimal import Dezimal
from domain.exchange_rate import CommodityExchangeRate
from domain.global_position import PositionQueryRequest, ProductType
from domain.native_entities import COMMODITIES
from infrastructure.repository.db.transaction_handler import TransactionHandler
from infrastructure.repository.position.position_repository import (
    PositionSQLRepository,
)


async def _signup(client):
    response = await client.post(
        "/api/v1/signup",
        json={"username": "testuser", "password": "securePass123"},
    )
    assert response.status_code == 204


async def _pieces(position_repo):
    grouped = await position_repo.get_last_grouped_by_entity(
        PositionQueryRequest(
            entities=[COMMODITIES.id], products=[ProductType.COMMODITY], real=True
        )
    )
    position = next(iter(grouped.values()))
    return position, {
        entry.name: entry for entry in position.products[ProductType.COMMODITY].entries
    }


@pytest.mark.asyncio
async def test_purchase_date_survives_saves_and_the_daily_refresh(client, db_client):
    await _signup(client)
    position_repo = PositionSQLRepository(client=db_client)
    transactions = TransactionHandler(client=db_client)
    metal_prices = AsyncMock()
    metal_prices.get_price.return_value = CommodityExchangeRate(
        unit=WeightUnit.TROY_OUNCE, currency="EUR", price=Dezimal("3000")
    )
    exchange = AsyncMock()
    exchange.get_matrix.return_value = {}
    save = SaveCommoditiesImpl(
        position_repo, exchange, metal_prices, AsyncMock(), transactions
    )

    await save.execute(
        UpdateCommodityPosition(
            registers=[
                CommodityRegister(
                    name="Coin",
                    type=CommodityType.GOLD,
                    amount=Dezimal("1"),
                    unit=WeightUnit.TROY_OUNCE,
                    initial_investment=Dezimal("2100"),
                    currency="EUR",
                    purchase_date=date(2020, 3, 2),
                ),
                CommodityRegister(
                    name="Bar",
                    type=CommodityType.SILVER,
                    amount=Dezimal("100"),
                    unit=WeightUnit.GRAM,
                    currency="EUR",
                ),
            ]
        )
    )

    position, pieces = await _pieces(position_repo)
    assert pieces["Coin"].purchase_date == date(2020, 3, 2)
    assert pieces["Bar"].purchase_date is None

    refresh = UpdateTrackedQuotesImpl(
        position_repo,
        AsyncMock(),
        AsyncMock(),
        AsyncMock(),
        AsyncMock(),
        AsyncMock(),
        AsyncMock(),
        AsyncMock(),
        AsyncMock(),
        transactions,
    )
    rates = {"EUR": {"XAU": Dezimal(1) / Dezimal("3100"), "XAG": Dezimal("0.03")}}
    saved_id = position.id
    result = await refresh._refresh_commodities(position, rates)

    assert result is not None
    refreshed, pieces = await _pieces(position_repo)
    assert refreshed.id != saved_id
    assert pieces["Coin"].market_value == Dezimal("3100.00")
    assert pieces["Coin"].purchase_date == date(2020, 3, 2)
    assert pieces["Bar"].purchase_date is None


def _register(name, piece_key=None):
    return CommodityRegister(
        name=name,
        type=CommodityType.GOLD,
        amount=Dezimal("1"),
        unit=WeightUnit.TROY_OUNCE,
        currency="EUR",
        piece_key=piece_key,
    )


@pytest.mark.asyncio
async def test_saves_keep_the_key_of_each_piece_edited(client, db_client):
    await _signup(client)
    position_repo = PositionSQLRepository(client=db_client)
    transactions = TransactionHandler(client=db_client)
    metal_prices = AsyncMock()
    metal_prices.get_price.return_value = CommodityExchangeRate(
        unit=WeightUnit.TROY_OUNCE, currency="EUR", price=Dezimal("3000")
    )
    exchange = AsyncMock()
    exchange.get_matrix.return_value = {}
    save = SaveCommoditiesImpl(
        position_repo, exchange, metal_prices, AsyncMock(), transactions
    )

    await save.execute(
        UpdateCommodityPosition(registers=[_register("Coin"), _register("Bar")])
    )
    _, first = await _pieces(position_repo)
    coin, bar = first["Coin"].piece_key, first["Bar"].piece_key
    assert coin is not None and bar is not None and coin != bar

    stranger = uuid4()
    await save.execute(
        UpdateCommodityPosition(
            registers=[
                _register("Krugerrand", coin),
                _register("Copy", coin),
                _register("Bar", None),
                _register("Other", stranger),
            ]
        )
    )
    position, second = await _pieces(position_repo)

    # an edit keeps the key; a new entry, a second claim and an unknown key
    # all start a piece of their own
    assert second["Krugerrand"].piece_key == coin
    assert second["Copy"].piece_key not in (None, coin)
    assert second["Bar"].piece_key not in (None, bar)
    assert second["Other"].piece_key not in (None, stranger)

    refresh = UpdateTrackedQuotesImpl(
        position_repo,
        AsyncMock(),
        AsyncMock(),
        AsyncMock(),
        AsyncMock(),
        AsyncMock(),
        AsyncMock(),
        AsyncMock(),
        AsyncMock(),
        transactions,
    )
    legacy = next(
        entry
        for entry in position.products[ProductType.COMMODITY].entries
        if entry.name == "Bar"
    )
    legacy_row = legacy.id
    # a row saved before keys existed
    legacy.piece_key = None
    rates = {"EUR": {"XAU": Dezimal(1) / Dezimal("3100")}}
    await refresh._refresh_commodities(position, rates)

    _, refreshed = await _pieces(position_repo)
    assert refreshed["Krugerrand"].piece_key == coin
    assert refreshed["Bar"].piece_key == legacy_row
    assert refreshed["Bar"].id != legacy_row
