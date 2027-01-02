import subprocess
import sys
from unittest.mock import AsyncMock

import pytest

from domain.dezimal import Dezimal
from domain.fetch_result import FetchOptions
from domain.global_position import ProductType
from domain.transactions import TxType
from infrastructure.client.entity.financial.degiro.degiro_fetcher import DegiroFetcher

PRODUCTS = {
    331868: {
        "name": "Apple Inc",
        "isin": "US0378331005",
        "symbol": "AAPL",
        "currency": "USD",
        "productType": "STOCK",
    },
    96008: {
        "name": "Vanguard FTSE All-World",
        "isin": "IE00B3RBWM25",
        "symbol": "VWRL",
        "currency": "EUR",
        "productType": "ETF",
    },
}
DOLLAR_BUY = {
    "id": 188748018,
    "productId": 331868,
    "date": "2020-03-11T18:01:46+01:00",
    "buysell": "B",
    "price": 275.0,
    "quantity": 10,
    "total": -2750.0,
    "fxRate": 1.127,
    "autoFxFeeInBaseCurrency": -2.440108825,
    "totalInBaseCurrency": -2440.108825,
    "feeInBaseCurrency": -0.54,
    "totalFeesInBaseCurrency": -2.980108825,
    "totalPlusFeeInBaseCurrency": -2440.648825,
    "totalPlusAllFeesInBaseCurrency": -2443.088933825,
}
EURO_BUY = {
    "id": 2,
    "productId": 96008,
    "date": "2026-03-11T18:01:46+01:00",
    "buysell": "B",
    "price": 100.0,
    "quantity": 3,
    "total": -300.0,
    "totalInBaseCurrency": -300.0,
    "feeInBaseCurrency": -2.0,
    "totalPlusFeeInBaseCurrency": -302.0,
}


async def _trade(raw_tx):
    fetcher = DegiroFetcher()
    fetcher._client = AsyncMock()
    fetcher._client.get_transactions_history.return_value = [raw_tx]
    fetcher._client.get_account_overview.return_value = []
    fetcher._client.get_products_info.return_value = PRODUCTS

    txs = await fetcher.transactions(set(), FetchOptions())

    return txs.investment[0]


@pytest.mark.asyncio
async def test_trade_in_dollars_keeps_every_amount_in_dollars():
    tx = await _trade(DOLLAR_BUY)

    assert tx.currency == "USD"
    assert tx.amount == Dezimal(2750)
    assert tx.fees == Dezimal("3.36")
    assert tx.net_amount == Dezimal("2753.36")
    assert tx.shares == Dezimal(10)


@pytest.mark.asyncio
async def test_sale_takes_the_fees_off_and_has_positive_shares():
    tx = await _trade(
        {
            **DOLLAR_BUY,
            "buysell": "S",
            "quantity": -10,
            "total": 2750.0,
            "totalInBaseCurrency": 2440.108825,
        }
    )

    assert tx.type == TxType.SELL
    assert tx.shares == Dezimal(10)
    assert tx.amount == Dezimal(2750)
    assert tx.net_amount == Dezimal("2746.64")


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", [(), ("totalInBaseCurrency",)])
async def test_trade_in_euros(missing):
    tx = await _trade({k: v for k, v in EURO_BUY.items() if k not in missing})

    assert tx.currency == "EUR"
    assert tx.amount == Dezimal(300)
    assert tx.fees == Dezimal(2)
    assert tx.net_amount == Dezimal(302)


@pytest.mark.asyncio
async def test_position_with_cash_and_closed_holdings():
    fetcher = DegiroFetcher()
    fetcher._client = AsyncMock()
    fetcher._client.get_portfolio.return_value = [
        {"id": "FLATEX_EUR", "positionType": "CASH", "size": 12.5, "value": 12.5},
        {"id": "331868", "size": 10, "value": 3000.0, "breakEvenPrice": 275.34},
        {"id": "96008", "size": 0, "value": 0},
    ]
    fetcher._client.get_cash_funds.return_value = [
        {"currencyCode": "EUR", "value": 12.5},
        {"currencyCode": "USD", "value": 0},
    ]
    fetcher._client.get_products_info.return_value = PRODUCTS

    position = await fetcher.global_position()

    fetcher._client.get_products_info.assert_awaited_once_with([331868, 96008])
    [stock] = position.products[ProductType.STOCK_ETF].entries
    assert (stock.ticker, stock.shares, stock.currency) == ("AAPL", Dezimal(10), "USD")
    assert stock.initial_investment == Dezimal("2753.4")
    [account] = position.products[ProductType.ACCOUNT].entries
    assert (account.currency, account.total) == ("EUR", Dezimal("12.5"))


def test_fetcher_does_not_load_the_library_until_it_is_used():
    script = (
        "import sys; from infrastructure.client.entity.financial.degiro.degiro_fetcher"
        " import DegiroFetcher; DegiroFetcher().cancel_login();"
        " sys.exit('degiro_connector' in sys.modules)"
    )

    assert subprocess.run([sys.executable, "-c", script], cwd="finanze").returncode == 0
