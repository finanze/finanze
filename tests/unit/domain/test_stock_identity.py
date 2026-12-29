import pytest

from domain.global_position import EquityType
from domain.stock_identity import StockCorrection, StockIdentity, stock_corrections

STOCK, ETF = EquityType.STOCK, EquityType.ETF
APPLE, WORLD, OTHER = "US0378331005", "IE00B4L5Y983", "ES0144580Y14"


def _corrected(*saved):
    return {
        (c.saved.ticker, c.saved.isin): (c.right.isin, c.right.type)
        for c in stock_corrections([StockIdentity(*stock) for stock in saved])
    }


@pytest.mark.parametrize("without_isin", ["", "AAPL", "037833100"])
def test_gets_the_isin_its_ticker_has_elsewhere(without_isin):
    assert _corrected(("AAPL", without_isin, STOCK), ("AAPL", APPLE, STOCK)) == {
        ("AAPL", without_isin): (APPLE, STOCK)
    }


@pytest.mark.parametrize(
    "saved",
    [
        # nobody knows it
        [("AAPL", "", STOCK), ("MSFT", APPLE, STOCK)],
        # the ticker was of two of them
        [("AAPL", "", STOCK), ("AAPL", APPLE, STOCK), ("AAPL", OTHER, STOCK)],
        # it may be the code of something else
        [("AAPL", "IE00MANUAL01", STOCK), ("AAPL", APPLE, STOCK)],
        [("", "", STOCK), ("", APPLE, STOCK)],
        [("AAPL", APPLE, STOCK), ("IWDA", WORLD, ETF)],
        [("AAPL", APPLE, None)],
    ],
)
def test_leaves_the_rest_as_they_are(saved):
    assert _corrected(*saved) == {}


def test_what_is_an_etf_once_is_always_one():
    saved = [
        StockIdentity("IWDA", "IWDA", STOCK),
        StockIdentity("IWDA", WORLD, STOCK),
        StockIdentity("EUNL", WORLD, ETF),
        StockIdentity("IWDA", WORLD, None),
    ]

    right = StockIdentity("IWDA", WORLD, ETF)
    assert sorted(stock_corrections(saved), key=str) == sorted(
        [StockCorrection(s, right) for s in saved if s.ticker == "IWDA"], key=str
    )
