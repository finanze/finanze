from dataclasses import dataclass as plain_dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Optional
from uuid import UUID

from domain.commodity import CommodityType, WeightUnit
from domain.dezimal import Dezimal
from domain.fetch_record import DataSource
from domain.global_position import EquityType, ProductType
from domain.transactions import TxType
from pydantic.dataclasses import dataclass


GAINS_PRODUCT_TYPES = frozenset(
    {
        ProductType.STOCK_ETF,
        ProductType.FUND,
        ProductType.CRYPTO,
        ProductType.COMMODITY,
        ProductType.DEPOSIT,
        ProductType.FACTORING,
        ProductType.REAL_ESTATE_CF,
        ProductType.ALTERNATIVE,
    }
)


class FixedIncomeAccrual(str, Enum):
    NONE = "NONE"
    NET = "NET"
    GROSS = "GROSS"


class GainsCalculationMode(str, Enum):
    HYBRID = "HYBRID"
    SNAPSHOTS = "SNAPSHOTS"


class GainsMethod(str, Enum):
    HYBRID_VALUE = "HYBRID_VALUE"
    SNAPSHOT_BOOK_BASIS = "SNAPSHOT_BOOK_BASIS"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class GainsBasis(str, Enum):
    NET_CONTRIBUTIONS = "NET_CONTRIBUTIONS"
    BOOK_BASIS = "BOOK_BASIS"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class GainsQuality(str, Enum):
    COMPLETE = "COMPLETE"
    ESTIMATED = "ESTIMATED"
    DEGRADED = "DEGRADED"
    UNAVAILABLE = "UNAVAILABLE"


class GainsBasisStatus(str, Enum):
    COMPLETE = "COMPLETE"
    PARTIAL_UNKNOWN = "PARTIAL_UNKNOWN"
    UNKNOWN = "UNKNOWN"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class GainsWarning(str, Enum):
    UNRECONCILED_FLOWS = "UNRECONCILED_FLOWS"
    REPLAYED_POSITIONS = "REPLAYED_POSITIONS"
    INFERRED_FLOWS = "INFERRED_FLOWS"
    ORPHAN_SELLS = "ORPHAN_SELLS"
    PARTIAL_COST_BASIS = "PARTIAL_COST_BASIS"
    FX_AT_CURRENT_RATES = "FX_AT_CURRENT_RATES"
    METAL_HISTORY_UNAVAILABLE = "METAL_HISTORY_UNAVAILABLE"


class GainsNotApplicableReason(str, Enum):
    IRR_UNVALUED_FLOWS = "IRR_UNVALUED_FLOWS"
    NO_COST_BASIS = "NO_COST_BASIS"


class GainsFlowProvenance(str, Enum):
    ACTIVITY = "ACTIVITY"
    SETTLEMENT = "SETTLEMENT"
    TRANSFER_PAIR = "TRANSFER_PAIR"
    OPENING_BASIS = "OPENING_BASIS"
    QUANTITY_RESIDUAL = "QUANTITY_RESIDUAL"
    NET_CONTRIBUTION_FALLBACK = "NET_CONTRIBUTION_FALLBACK"
    REPLAYED_POSITIONS = "REPLAYED_POSITIONS"
    UNKNOWN = "UNKNOWN"


@dataclass
class GainsAssetFilter:
    product_type: ProductType
    asset_keys: list[str] = field(default_factory=list)
    portfolio_names: list[str] = field(default_factory=list)
    equity_types: list[EquityType] = field(default_factory=list)
    wallet_ids: list[UUID] = field(default_factory=list)

    def __post_init__(self):
        if self.product_type not in GAINS_PRODUCT_TYPES:
            raise ValueError(
                f"Unsupported gains product type: {self.product_type.value}"
            )
        if self.portfolio_names and self.product_type != ProductType.FUND:
            raise ValueError("Portfolio filters are only supported for funds.")
        if self.equity_types and self.product_type != ProductType.STOCK_ETF:
            raise ValueError(
                "Equity type filters are only supported for stocks and ETFs."
            )
        if self.wallet_ids and self.product_type != ProductType.CRYPTO:
            raise ValueError("Wallet filters are only supported for crypto.")


@dataclass
class GainsTimelineQuery:
    assets: list[GainsAssetFilter]
    base_currency: str = "EUR"
    entities: Optional[list[UUID]] = None
    from_date: Optional[date] = None
    to_date: Optional[date] = None
    accrue_fixed_income: FixedIncomeAccrual = FixedIncomeAccrual.NONE
    calculation_mode: GainsCalculationMode = GainsCalculationMode.HYBRID

    def __post_init__(self):
        if not self.assets:
            raise ValueError("At least one gains asset filter is required")


# plain from here on: there are thousands of them, already with their types, and
# checking them again takes seconds on a phone
@plain_dataclass
class CommodityLot:
    """One hand-entered piece of a commodity holding: its weight in troy
    ounces, what it is worth and cost as saved, and when it was bought."""

    weight: Dezimal
    market_value: Dezimal
    cost_basis: Optional[Dezimal] = None
    purchase_date: Optional[date] = None
    # the stored row, and the piece it continues when saved with a key
    row_id: Optional[str] = None
    piece_key: Optional[str] = None


@plain_dataclass
class AssetValuation:
    product_type: ProductType
    asset_key: str
    currency: str
    market_value: Dezimal
    portfolio_name: Optional[str] = None
    equity_type: Optional[EquityType] = None
    quantity: Optional[Dezimal] = None
    cost_basis: Optional[Dezimal] = None
    # only when the cost was recorded in a currency other than the value's
    cost_currency: Optional[str] = None
    # (currency, cost) of holdings read as one whose costs cannot be added as is
    cost_parts: tuple[tuple[str, Dezimal], ...] = ()
    interest_rate: Optional[Dezimal] = None
    start_date: Optional[date] = None
    maturity: Optional[date] = None
    extended_maturity: Optional[date] = None
    extended_interest_rate: Optional[Dezimal] = None
    late_interest_rate: Optional[Dezimal] = None
    commodity_type: Optional[CommodityType] = None
    weight: Optional[Dezimal] = None
    weight_unit: Optional[WeightUnit] = None
    wallet_id: Optional[UUID] = None
    lots: tuple[CommodityLot, ...] = ()
    # saved before the commodity cutoff: priced from the metal history on
    # every day it is held, also after the cutoff until the next save
    priced_from_history: bool = False


@plain_dataclass
class AssetSnapshot:
    holder: str
    moment: datetime
    valuations: list[AssetValuation] = field(default_factory=list)
    holder_deleted_at: Optional[date] = None
    entity_id: Optional[str] = None
    source: Optional[DataSource] = None
    # when what it holds was saved, if it only repeats an older position
    saved_on: Optional[date] = None


@plain_dataclass
class GainsFlow:
    holder: str
    product_type: ProductType
    asset_key: str
    moment: datetime
    amount: Dezimal
    currency: str
    portfolio_name: Optional[str] = None
    equity_type: Optional[EquityType] = None
    quantity: Optional[Dezimal] = None
    price: Optional[Dezimal] = None
    split_ratio: Optional[Dezimal] = None
    net_amount: Optional[Dezimal] = None
    fees: Dezimal = Dezimal(0)
    retentions: Dezimal = Dezimal(0)
    transaction_type: Optional[TxType] = None
    wallet_id: Optional[UUID] = None
    name: Optional[str] = None
    related_portfolios: list[str] = field(default_factory=list)
    entity_id: Optional[str] = None
    source: Optional[DataSource] = None
    # the day the alternative investment it belongs to ended, if kept by hand
    closed_on: Optional[date] = None
    # its place among the movements told through that investment, whose saved
    # positions are in step with them
    told_order: Optional[int] = None
    # the day it is seen in those positions, when known
    shown_on: Optional[date] = None


@plain_dataclass
class GainsSplit:
    product_type: ProductType
    asset_key: str
    day: date
    ratio: Dezimal


@plain_dataclass
class GainsSettlement:
    holder: str
    product_type: ProductType
    asset_key: str
    moment: datetime
    net_proceeds: Dezimal
    currency: str
    entity_id: Optional[str] = None
    source: Optional[DataSource] = None


@plain_dataclass
class GainsMetrics:
    value: Dezimal = Dezimal(0)
    cost_basis: Dezimal = Dezimal(0)
    net_contributions: Dezimal = Dezimal(0)
    gain: Optional[Dezimal] = None
    period_return: Optional[Dezimal] = None
    index: Optional[Dezimal] = None
    # cumulative money in (positive) and out counted by period_return and index;
    # unlike net_contributions, a holding first recorded without trades enters
    # at its market value instead of its cost
    net_return_flows: Optional[Dezimal] = None


@plain_dataclass
class GainsTimelinePoint:
    date: date
    metrics: GainsMetrics
    breakdown: dict[str, GainsMetrics] = field(default_factory=dict)
    estimated: bool = False


@plain_dataclass
class GainsTimeline:
    currency: str
    points: list[GainsTimelinePoint] = field(default_factory=list)
    method: GainsMethod = GainsMethod.HYBRID_VALUE
    basis: GainsBasis = GainsBasis.NET_CONTRIBUTIONS
    quality: GainsQuality = GainsQuality.COMPLETE
    basis_status: GainsBasisStatus = GainsBasisStatus.NOT_APPLICABLE
    xirr: Optional[Dezimal] = None
    annualized_xirr: Optional[Dezimal] = None
    opening_value: Optional[Dezimal] = None
    warnings: list[GainsWarning] = field(default_factory=list)
    not_applicable_reasons: list[GainsNotApplicableReason] = field(default_factory=list)
    observed_until: Optional[date] = None
