from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from dateutil.tz import tzlocal

from domain.dezimal import Dezimal
from domain.entity import Entity, EntityOrigin, EntityType
from domain.exception.exceptions import InvalidGoal
from domain.fetch_record import DataSource
from domain.global_position import ProductType
from domain.goal import (
    Goal,
    GoalMetric,
    contributed_amount,
    normalize_goal,
    same_scope,
    validate_goal,
)
from domain.transactions import CryptoCurrencyTx, FundTx, StockTx, TxType

ENTITY = Entity(
    id=uuid4(),
    name="Broker",
    natural_id=None,
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.MANUAL,
    icon_url=None,
)


def _goal(**overrides) -> Goal:
    values = {
        "id": None,
        "product_type": ProductType.FUND,
        "target_amount": Dezimal("10000"),
        "currency": "EUR",
    }
    return Goal(**{**values, **overrides})


def _fund_tx(amount, tx_type, day: date, isin="IE00B4L5Y983", currency="EUR"):
    return FundTx(
        id=uuid4(),
        ref=str(uuid4()),
        name="World fund",
        amount=Dezimal(amount),
        currency=currency,
        type=tx_type,
        date=datetime(day.year, day.month, day.day, 12, tzinfo=tzlocal()),
        entity=ENTITY,
        source=DataSource.REAL,
        product_type=ProductType.FUND,
        price=Dezimal(1),
        fees=Dezimal(0),
        isin=isin,
    )


def _identity(amount, currency):
    return amount


def test_normalize_goal_cleans_scope_and_computed_fields():
    goal = _goal(
        currency=" eur ",
        asset_key="  ",
        asset_name="Orphan name",
        start_date=date(2026, 1, 1),
        contributed=Dezimal(5),
    )

    normalize_goal(goal)

    assert goal.currency == "EUR"
    assert goal.asset_key is None
    assert goal.asset_name is None
    assert goal.start_date is None
    assert goal.contributed is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"product_type": ProductType.LOAN},
        {"target_amount": Dezimal(0)},
        {"target_amount": Dezimal("-5")},
        {"target_amount": Dezimal("1e400")},
        {"currency": "EU"},
        {"currency": "E1R"},
        {"product_type": ProductType.DEPOSIT, "asset_key": "Deposit 1"},
        {"asset_key": "X" * 129},
        {"asset_key": "ISIN", "asset_name": "N" * 201},
        {"metric": GoalMetric.CONTRIBUTED},
        {
            "metric": GoalMetric.CONTRIBUTED,
            "product_type": ProductType.COMMODITY,
            "start_date": date(2026, 1, 1),
        },
        {
            "metric": GoalMetric.CONTRIBUTED,
            "start_date": date(2026, 6, 1),
            "target_date": date(2026, 6, 1),
        },
    ],
)
def test_validate_goal_rejects_invalid_goals(overrides):
    with pytest.raises(InvalidGoal):
        validate_goal(_goal(**overrides))


@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"product_type": ProductType.ACCOUNT},
        {"asset_key": "IE00B4L5Y983", "asset_name": "World fund"},
        {"target_date": date(2020, 1, 1)},
        {
            "metric": GoalMetric.CONTRIBUTED,
            "product_type": ProductType.CRYPTO,
            "asset_key": "BTC",
            "start_date": date(2026, 1, 1),
            "target_date": date(2026, 12, 31),
        },
    ],
)
def test_validate_goal_accepts_supported_goals(overrides):
    validate_goal(_goal(**overrides))


def test_same_scope_ignores_asset_key_case():
    assert same_scope(_goal(asset_key="btc"), _goal(asset_key="BTC"))
    assert same_scope(_goal(), _goal(metric=GoalMetric.CONTRIBUTED))
    assert not same_scope(_goal(), _goal(asset_key="BTC"))
    assert not same_scope(_goal(), _goal(product_type=ProductType.CRYPTO))


def test_contributed_amount_is_none_for_value_goals():
    assert contributed_amount(_goal(), [], _identity) is None


def test_contributed_amount_nets_category_buys_and_sells_within_the_period():
    goal = _goal(
        metric=GoalMetric.CONTRIBUTED,
        start_date=date(2026, 1, 1),
        target_date=date(2026, 12, 31),
    )
    txs = [
        _fund_tx("500", TxType.BUY, date(2025, 12, 31)),
        _fund_tx("1000", TxType.BUY, date(2026, 1, 1)),
        _fund_tx("-250.555", TxType.SELL, date(2026, 6, 1)),
        _fund_tx("300", TxType.BUY, date(2026, 12, 31), isin="LU0000000001"),
        _fund_tx("900", TxType.BUY, date(2027, 1, 1)),
        _fund_tx("40", TxType.DIVIDEND, date(2026, 3, 1)),
        _fund_tx("700", TxType.SWITCH_TO, date(2026, 3, 1)),
    ]

    assert contributed_amount(goal, txs, _identity) == Dezimal("1049.44")


def test_contributed_amount_matches_a_single_asset_and_counts_switches():
    goal = _goal(
        metric=GoalMetric.CONTRIBUTED,
        asset_key="ie00b4l5y983",
        start_date=date(2026, 1, 1),
    )
    txs = [
        _fund_tx("1000", TxType.BUY, date(2026, 2, 1)),
        _fund_tx("400", TxType.SWITCH_TO, date(2026, 3, 1)),
        _fund_tx("150", TxType.SWITCH_FROM, date(2026, 4, 1)),
        _fund_tx("999", TxType.BUY, date(2026, 2, 1), isin="LU0000000001"),
    ]

    assert contributed_amount(goal, txs, _identity) == Dezimal("1250")


def test_contributed_amount_matches_stocks_and_crypto_by_their_keys():
    common = {
        "id": uuid4(),
        "ref": "ref",
        "amount": Dezimal("100"),
        "currency": "EUR",
        "type": TxType.BUY,
        "date": datetime(2026, 2, 1, 12, tzinfo=tzlocal()),
        "entity": ENTITY,
        "source": DataSource.REAL,
        "price": Dezimal(1),
        "fees": Dezimal(0),
    }
    stock = StockTx(
        **common, name="Apple", product_type=ProductType.STOCK_ETF, ticker="AAPL"
    )
    crypto = CryptoCurrencyTx(
        **common,
        name="Bitcoin",
        product_type=ProductType.CRYPTO,
        symbol="btc",
        currency_amount=Dezimal("0.001"),
    )
    start = date(2026, 1, 1)

    stock_goal = _goal(
        product_type=ProductType.STOCK_ETF,
        metric=GoalMetric.CONTRIBUTED,
        asset_key="AAPL",
        start_date=start,
    )
    crypto_goal = _goal(
        product_type=ProductType.CRYPTO,
        metric=GoalMetric.CONTRIBUTED,
        asset_key="BTC",
        start_date=start,
    )

    assert contributed_amount(stock_goal, [stock, crypto], _identity) == Dezimal(100)
    assert contributed_amount(crypto_goal, [stock, crypto], _identity) == Dezimal(100)


def _crypto_tx(tx_type, symbol, currency, amount="100", when=None):
    return CryptoCurrencyTx(
        id=uuid4(),
        ref=str(uuid4()),
        name=f"{symbol}{currency}",
        amount=Dezimal(amount),
        currency=currency,
        type=tx_type,
        date=when or datetime(2026, 2, 1, 12, tzinfo=tzlocal()),
        entity=ENTITY,
        source=DataSource.REAL,
        product_type=ProductType.CRYPTO,
        price=Dezimal(1),
        fees=Dezimal(0),
        symbol=symbol,
        currency_amount=Dezimal(1),
    )


def test_contributed_amount_ignores_crypto_to_crypto_trades_in_the_category():
    start = date(2026, 1, 1)
    category = _goal(
        product_type=ProductType.CRYPTO,
        metric=GoalMetric.CONTRIBUTED,
        start_date=start,
    )
    asset = _goal(
        product_type=ProductType.CRYPTO,
        metric=GoalMetric.CONTRIBUTED,
        asset_key="ETH",
        start_date=start,
    )
    txs = [
        _crypto_tx(TxType.BUY, "BTC", "EUR", "1000"),
        _crypto_tx(TxType.BUY, "ETH", "BTC", "0.5"),
        _crypto_tx(TxType.SELL, "ETH", "USDT", "200"),
        _crypto_tx(TxType.SELL, "EUR", "USDT", "300"),
        _crypto_tx(TxType.BUY, "EUR", "USDT", "50"),
    ]

    assert contributed_amount(category, txs, _identity) == Dezimal("1250")
    assert contributed_amount(asset, txs, _identity) == Dezimal("-199.5")


def test_contributed_amount_uses_the_local_day_of_each_transaction():
    local_midnight = datetime(2026, 1, 1, 0, 30, tzinfo=tzlocal())
    goal = _goal(
        product_type=ProductType.CRYPTO,
        metric=GoalMetric.CONTRIBUTED,
        start_date=date(2026, 1, 1),
        target_date=date(2026, 1, 1),
    )
    txs = [
        _crypto_tx(
            TxType.BUY,
            "BTC",
            "EUR",
            when=local_midnight.astimezone(timezone(timedelta(hours=-5))),
        ),
        _crypto_tx(
            TxType.BUY,
            "BTC",
            "EUR",
            "7",
            when=(local_midnight + timedelta(days=1)).astimezone(
                timezone(timedelta(hours=-5))
            ),
        ),
    ]

    assert contributed_amount(goal, txs, _identity) == Dezimal("100")


def test_contributed_amount_is_unknown_when_a_conversion_is_missing():
    goal = _goal(metric=GoalMetric.CONTRIBUTED, start_date=date(2026, 1, 1))
    txs = [
        _fund_tx("1000", TxType.BUY, date(2026, 2, 1)),
        _fund_tx("100", TxType.BUY, date(2026, 2, 2), currency="JPY"),
    ]

    def convert(amount, currency):
        return amount if currency == "EUR" else None

    assert contributed_amount(goal, txs, convert) is None
