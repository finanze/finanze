from datetime import date

import pytest

from domain.dezimal import Dezimal
from domain.exception.exceptions import MissingFieldsError
from domain.global_position import ProductType
from domain.manual_entry_options import (
    ManualEntryOptions,
    ManualPurchase,
    ManualShareChange,
    ShareChangeKind,
)
from infrastructure.controller.mappers.manual_position_mapper import (
    map_manual_entry_options,
)


def test_options_stay_aligned_with_their_entries():
    options = map_manual_entry_options(
        {
            "DEPOSIT": {
                "entries": [
                    {"name": "first"},
                    {"name": "second", "tx_options": {"create_transactions": False}},
                ]
            },
            "ACCOUNT": {"entries": [{"name": "plain"}]},
        }
    )

    assert options == {
        ProductType.DEPOSIT: [None, ManualEntryOptions(create_transactions=False)]
    }


def test_purchases_and_share_changes_are_parsed():
    options = map_manual_entry_options(
        {
            "STOCK_ETF": {
                "entries": [
                    {
                        "tx_options": {
                            "purchases": [
                                {"date": "2025-01-10", "shares": "80", "price": "45"},
                                {
                                    "date": "2025-02-10",
                                    "shares": 40,
                                    "price": 50,
                                    "fees": 2,
                                },
                            ]
                        }
                    },
                    {
                        "tx_options": {
                            "share_change": {
                                "kind": "TRADE",
                                "date": "2025-03-01",
                                "price": "52.5",
                            }
                        }
                    },
                ]
            }
        }
    )

    [purchases, change] = options[ProductType.STOCK_ETF]
    assert purchases.purchases == [
        ManualPurchase(date=date(2025, 1, 10), shares=Dezimal(80), price=Dezimal(45)),
        ManualPurchase(
            date=date(2025, 2, 10),
            shares=Dezimal(40),
            price=Dezimal(50),
            fees=Dezimal(2),
        ),
    ]
    assert change.share_change == ManualShareChange(
        kind=ShareChangeKind.TRADE, date=date(2025, 3, 1), price=Dezimal("52.5")
    )


def test_a_trade_needs_its_date_and_price():
    with pytest.raises(MissingFieldsError):
        map_manual_entry_options(
            {"FUND": [{"tx_options": {"share_change": {"kind": "TRADE", "price": 10}}}]}
        )


def test_a_correction_needs_nothing_else():
    options = map_manual_entry_options(
        {"FUND": [{"tx_options": {"share_change": {"kind": "CORRECTION"}}}]}
    )

    assert options[ProductType.FUND][0].share_change == ManualShareChange(
        kind=ShareChangeKind.CORRECTION
    )
