from datetime import date, datetime
from enum import Enum
from typing import Callable, Optional
from uuid import UUID

from dateutil.tz import tzlocal
from pydantic.dataclasses import dataclass

from domain.constants import FIAT_CURRENCIES
from domain.dezimal import Dezimal
from domain.exception.exceptions import InvalidGoal
from domain.global_position import ProductType
from domain.transactions import (
    BaseInvestmentTx,
    CryptoCurrencyTx,
    FundTx,
    StockTx,
    TxType,
)

MAX_GOAL_TARGET_AMOUNT = Dezimal("1e15")
MAX_GOAL_ASSET_KEY_LENGTH = 128
MAX_GOAL_ASSET_NAME_LENGTH = 200


class GoalMetric(str, Enum):
    VALUE = "VALUE"
    CONTRIBUTED = "CONTRIBUTED"


GOAL_PRODUCT_TYPES = {
    ProductType.ACCOUNT,
    ProductType.STOCK_ETF,
    ProductType.FUND,
    ProductType.CRYPTO,
    ProductType.COMMODITY,
    ProductType.DEPOSIT,
    ProductType.FACTORING,
    ProductType.REAL_ESTATE_CF,
    ProductType.ALTERNATIVE,
}

ASSET_GOAL_PRODUCT_TYPES = {
    ProductType.STOCK_ETF,
    ProductType.FUND,
    ProductType.CRYPTO,
    ProductType.COMMODITY,
}

CONTRIBUTED_GOAL_PRODUCT_TYPES = {
    ProductType.STOCK_ETF,
    ProductType.FUND,
    ProductType.CRYPTO,
}

CONTRIBUTION_DIRECTIONS = {
    TxType.BUY: 1,
    TxType.INVESTMENT: 1,
    TxType.SUBSCRIPTION: 1,
    TxType.SELL: -1,
    TxType.REPAYMENT: -1,
}

# A switch moves money between assets, so it only counts towards a single asset
ASSET_CONTRIBUTION_DIRECTIONS = {
    **CONTRIBUTION_DIRECTIONS,
    TxType.SWITCH_TO: 1,
    TxType.SWITCH_FROM: -1,
}


@dataclass
class Goal:
    id: Optional[UUID]
    product_type: ProductType
    target_amount: Dezimal
    currency: str
    metric: GoalMetric = GoalMetric.VALUE
    asset_key: Optional[str] = None
    asset_name: Optional[str] = None
    start_date: Optional[date] = None
    target_date: Optional[date] = None
    created_at: Optional[datetime] = None
    contributed: Optional[Dezimal] = None


def normalize_goal(goal: Goal):
    goal.currency = (goal.currency or "").strip().upper()
    goal.asset_key = (goal.asset_key or "").strip() or None
    goal.asset_name = (goal.asset_name or "").strip() or None
    if goal.asset_key is None:
        goal.asset_name = None
    if goal.metric == GoalMetric.VALUE:
        goal.start_date = None
    goal.contributed = None


def validate_goal(goal: Goal):
    if goal.product_type not in GOAL_PRODUCT_TYPES:
        raise InvalidGoal("Goals are not supported for this product type")
    if goal.target_amount <= 0:
        raise InvalidGoal("Target amount must be greater than zero")
    if goal.target_amount > MAX_GOAL_TARGET_AMOUNT:
        raise InvalidGoal("Target amount is too large")
    if len(goal.currency) != 3 or not goal.currency.isalpha():
        raise InvalidGoal("Currency must be a three letter code")
    if goal.asset_key is not None:
        if goal.product_type not in ASSET_GOAL_PRODUCT_TYPES:
            raise InvalidGoal("This product type only supports category goals")
        if len(goal.asset_key) > MAX_GOAL_ASSET_KEY_LENGTH:
            raise InvalidGoal("Asset key is too long")
    if goal.asset_name and len(goal.asset_name) > MAX_GOAL_ASSET_NAME_LENGTH:
        raise InvalidGoal("Asset name is too long")
    if goal.metric == GoalMetric.CONTRIBUTED:
        if goal.product_type not in CONTRIBUTED_GOAL_PRODUCT_TYPES:
            raise InvalidGoal(
                "Contribution goals are not supported for this product type"
            )
        if goal.start_date is None:
            raise InvalidGoal("Contribution goals require a start date")
    if (
        goal.start_date is not None
        and goal.target_date is not None
        and goal.target_date <= goal.start_date
    ):
        raise InvalidGoal("Target date must be after the start date")


def same_scope(goal: Goal, other: Goal) -> bool:
    return (
        goal.product_type == other.product_type
        and (goal.asset_key or "").upper() == (other.asset_key or "").upper()
    )


def tx_asset_key(tx: BaseInvestmentTx) -> Optional[str]:
    if isinstance(tx, StockTx):
        return tx.isin or tx.ticker or tx.name
    if isinstance(tx, FundTx):
        return tx.isin or tx.name
    if isinstance(tx, CryptoCurrencyTx):
        return tx.symbol
    return None


def _category_direction(tx: BaseInvestmentTx, direction: int) -> Optional[int]:
    if not isinstance(tx, CryptoCurrencyTx):
        return direction
    fiat_symbol = (tx.symbol or "").upper() in FIAT_CURRENCIES
    fiat_currency = (tx.currency or "").upper() in FIAT_CURRENCIES
    # A trade between two cryptos moves no money into or out of the category
    if fiat_symbol == fiat_currency:
        return None
    # Pairs quoted the other way round, such as EUR/USDT, sell fiat to buy crypto
    return -direction if fiat_symbol else direction


def contributed_amount(
    goal: Goal,
    txs: list[BaseInvestmentTx],
    convert: Callable[[Dezimal, str], Optional[Dezimal]],
) -> Optional[Dezimal]:
    if goal.metric != GoalMetric.CONTRIBUTED or goal.start_date is None:
        return None

    directions = (
        ASSET_CONTRIBUTION_DIRECTIONS if goal.asset_key else CONTRIBUTION_DIRECTIONS
    )
    asset_key = goal.asset_key.upper() if goal.asset_key else None
    total = Dezimal(0)
    for tx in txs:
        direction = directions.get(tx.type)
        if direction is None or tx.product_type != goal.product_type:
            continue
        day = tx.date.astimezone(tzlocal()).date()
        if day < goal.start_date:
            continue
        if goal.target_date is not None and day > goal.target_date:
            continue
        if asset_key is not None:
            if (tx_asset_key(tx) or "").upper() != asset_key:
                continue
        else:
            direction = _category_direction(tx, direction)
            if direction is None:
                continue
        amount = convert(abs(tx.amount), tx.currency)
        if amount is None:
            return None
        total += amount * direction
    return round(total, 2)
