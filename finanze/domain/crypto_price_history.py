from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from domain.dezimal import Dezimal

CRYPTO_HISTORY_CURRENCY = "USD"
# two providers further apart than this are not talking about the same price
CRYPTO_PRICE_AGREEMENT = Dezimal("0.05")
# a close takes a while to be published once the day ends
CLOSE_SETTLE_TIME = timedelta(hours=1)


@dataclass(frozen=True)
class CryptoDailyClose:
    """What a coin was worth when a day ended in UTC, in dollars."""

    day: date
    price: Dezimal
    source: str
    # the provider only knows a price of that day, not its close
    approximate: bool = False


def closes_at(day: date) -> datetime:
    """Coins trade all day: one ends when the next begins, in UTC."""
    return datetime.combine(day + timedelta(days=1), time(), tzinfo=timezone.utc)


def is_settled(day: date, now: datetime) -> bool:
    return closes_at(day) + CLOSE_SETTLE_TIME <= now


def agree(one: Dezimal, other: Dezimal) -> bool:
    return abs(one - other) <= CRYPTO_PRICE_AGREEMENT * max(one, other)
