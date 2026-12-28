from datetime import date, datetime
from enum import Enum
from typing import Optional
from uuid import UUID

from domain.dezimal import Dezimal
from pydantic.dataclasses import dataclass


class FlowStatus(str, Enum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"
    COMPLETED = "COMPLETED"


class FlowFrequency(str, Enum):
    DAILY = "DAILY"
    WEEKLY = "WEEKLY"
    BIWEEKLY = "BIWEEKLY"
    SEMIMONTHLY = "SEMIMONTHLY"
    MONTHLY = "MONTHLY"
    EVERY_TWO_MONTHS = "EVERY_TWO_MONTHS"
    QUARTERLY = "QUARTERLY"
    EVERY_FOUR_MONTHS = "EVERY_FOUR_MONTHS"
    SEMIANNUALLY = "SEMIANNUALLY"
    YEARLY = "YEARLY"


MONTHLY_MULTIPLIERS = {
    FlowFrequency.DAILY: Dezimal("30"),
    FlowFrequency.WEEKLY: Dezimal("4.33"),
    FlowFrequency.BIWEEKLY: Dezimal(26) / Dezimal(12),
    FlowFrequency.SEMIMONTHLY: Dezimal("2"),
    FlowFrequency.MONTHLY: Dezimal("1"),
    FlowFrequency.EVERY_TWO_MONTHS: Dezimal(1) / Dezimal(2),
    FlowFrequency.QUARTERLY: Dezimal(1) / Dezimal(3),
    FlowFrequency.EVERY_FOUR_MONTHS: Dezimal(1) / Dezimal(4),
    FlowFrequency.SEMIANNUALLY: Dezimal(1) / Dezimal(6),
    FlowFrequency.YEARLY: Dezimal(1) / Dezimal(12),
}

PAYMENTS_PER_YEAR = {
    FlowFrequency.DAILY: 365,
    FlowFrequency.WEEKLY: 52,
    FlowFrequency.BIWEEKLY: 26,
    FlowFrequency.SEMIMONTHLY: 24,
    FlowFrequency.MONTHLY: 12,
    FlowFrequency.EVERY_TWO_MONTHS: 6,
    FlowFrequency.QUARTERLY: 4,
    FlowFrequency.EVERY_FOUR_MONTHS: 3,
    FlowFrequency.SEMIANNUALLY: 2,
    FlowFrequency.YEARLY: 1,
}


class FlowType(str, Enum):
    EARNING = "EARNING"
    EXPENSE = "EXPENSE"


@dataclass
class RealEstateFlowInfo:
    flow_subtype: str
    linked_loan_hash: Optional[str] = None


@dataclass
class PeriodicFlow:
    id: Optional[UUID]
    name: str
    amount: Dezimal
    currency: str
    flow_type: FlowType
    frequency: FlowFrequency
    category: Optional[str]
    enabled: bool
    since: date
    until: Optional[date]
    icon: Optional[str]
    linked: Optional[bool] = None
    real_estate_flow: Optional[RealEstateFlowInfo] = None
    next_date: Optional[date] = None
    max_amount: Optional[Dezimal] = None
    label_id: Optional[UUID] = None


@dataclass
class PendingFlow:
    id: Optional[UUID]
    name: str
    amount: Dezimal
    currency: str
    flow_type: FlowType
    category: Optional[str]
    status: FlowStatus
    date: Optional[date]
    icon: Optional[str]
    status_changed_at: Optional[datetime] = None


@dataclass
class SettlePendingFlowRequest:
    flow_id: UUID
    account_id: UUID


class FlowSortField(str, Enum):
    AMOUNT = "amount"
    DATE = "date"


class SortOrder(str, Enum):
    ASC = "asc"
    DESC = "desc"


@dataclass
class PendingFlowQuery:
    statuses: Optional[list[FlowStatus]] = None
    flow_type: Optional[FlowType] = None
    categories: Optional[list[str]] = None
    sort_by: FlowSortField = FlowSortField.AMOUNT
    order: SortOrder = SortOrder.DESC
    page: Optional[int] = None
    limit: Optional[int] = None
    include_stats: bool = False
    include_categories: bool = False


@dataclass
class CategoryStat:
    category: Optional[str]
    amounts: dict[str, Dezimal]
    name: Optional[str] = None


@dataclass
class FlowTypeStat:
    totals: dict[str, Dezimal]
    by_category: list[CategoryStat]
    count: int


@dataclass
class PendingFlowStats:
    earning: FlowTypeStat
    expense: FlowTypeStat


@dataclass
class PendingFlowPage:
    entries: list[PendingFlow]
    total: int
    page: Optional[int]
    limit: Optional[int]
    has_more: bool
    stats: Optional[PendingFlowStats] = None
    categories: Optional[list[str]] = None
