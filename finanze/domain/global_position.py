from dataclasses import field
import hashlib
from datetime import date, datetime
from enum import Enum
from typing import List, Optional, Union
from uuid import UUID

from dateutil.tz import tzlocal
from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from domain.base import BaseData
from domain.commodity import CommodityRegister
from domain.crypto import (
    CryptoAsset,
    CryptoCurrencyType,
    CryptoPositionType,
    AddressSource,
    HDWallet,
    normalize_contract_address,
)
from domain.dezimal import Dezimal
from domain.earnings_expenses import FlowFrequency
from domain.entity import Entity
from domain.exception.exceptions import MissingFieldsError
from domain.external_integration import ExternalIntegrationId
from domain.fetch_record import DataSource
from domain.manual_entry_options import ManualEntryOptions
from domain.profitability import annualized_profitability


@dataclass
class ManualEntryData:
    tracker_key: Optional[str] = None
    track: bool = False
    tracking_ref_outstanding: Optional[Dezimal] = None
    tracking_ref_date: Optional[date] = None


class ProductType(str, Enum):
    ACCOUNT = "ACCOUNT"
    CARD = "CARD"
    LOAN = "LOAN"
    STOCK_ETF = "STOCK_ETF"
    FUND = "FUND"
    FUND_PORTFOLIO = "FUND_PORTFOLIO"
    DEPOSIT = "DEPOSIT"
    FACTORING = "FACTORING"
    REAL_ESTATE_CF = "REAL_ESTATE_CF"
    CROWDLENDING = "CROWDLENDING"
    CRYPTO = "CRYPTO"
    COMMODITY = "COMMODITY"
    BOND = "BOND"
    CREDIT = "CREDIT"
    DERIVATIVE = "DERIVATIVE"
    MARKET_FORECAST = "MARKET_FORECAST"
    ALTERNATIVE = "ALTERNATIVE"


class AccountType(str, Enum):
    CHECKING = "CHECKING"
    VIRTUAL_WALLET = "VIRTUAL_WALLET"
    BROKERAGE = "BROKERAGE"
    SAVINGS = "SAVINGS"
    FUND_PORTFOLIO = "FUND_PORTFOLIO"


@dataclass
class Account(BaseData):
    id: Optional[UUID]
    total: Dezimal
    currency: str
    type: AccountType
    name: Optional[str] = None
    iban: Optional[str] = None
    interest: Optional[Dezimal] = None
    retained: Optional[Dezimal] = None
    pending_transfers: Optional[Dezimal] = None
    source: DataSource = DataSource.REAL


class CardType(str, Enum):
    CREDIT = "CREDIT"
    DEBIT = "DEBIT"


@dataclass
class Card(BaseData):
    id: Optional[UUID]
    currency: str
    type: CardType
    used: Dezimal
    active: bool = True
    limit: Optional[Dezimal] = None
    name: Optional[str] = None
    ending: Optional[str | int] = None
    related_account: Optional[UUID] = None
    source: DataSource = DataSource.REAL


class LoanType(str, Enum):
    MORTGAGE = "MORTGAGE"
    STANDARD = "STANDARD"


class InterestType(str, Enum):
    FIXED = "FIXED"
    VARIABLE = "VARIABLE"
    MIXED = "MIXED"


class InstallmentFrequency(str, Enum):
    WEEKLY = "WEEKLY"
    BIWEEKLY = "BIWEEKLY"
    SEMIMONTHLY = "SEMIMONTHLY"
    MONTHLY = "MONTHLY"
    BIMONTHLY = "BIMONTHLY"
    QUARTERLY = "QUARTERLY"
    SEMIANNUAL = "SEMIANNUAL"
    YEARLY = "YEARLY"

    @property
    def payments_per_year(self) -> int:
        return {
            "WEEKLY": 52,
            "BIWEEKLY": 26,
            "SEMIMONTHLY": 24,
            "MONTHLY": 12,
            "BIMONTHLY": 6,
            "QUARTERLY": 4,
            "SEMIANNUAL": 2,
            "YEARLY": 1,
        }[self.value]


INSTALLMENT_TO_FLOW_FREQ = {
    InstallmentFrequency.WEEKLY: FlowFrequency.WEEKLY,
    InstallmentFrequency.BIWEEKLY: FlowFrequency.BIWEEKLY,
    InstallmentFrequency.SEMIMONTHLY: FlowFrequency.SEMIMONTHLY,
    InstallmentFrequency.MONTHLY: FlowFrequency.MONTHLY,
    InstallmentFrequency.BIMONTHLY: FlowFrequency.EVERY_TWO_MONTHS,
    InstallmentFrequency.QUARTERLY: FlowFrequency.QUARTERLY,
    InstallmentFrequency.SEMIANNUAL: FlowFrequency.SEMIANNUALLY,
    InstallmentFrequency.YEARLY: FlowFrequency.YEARLY,
}


def compute_loan_hash(entity_id: str, loan_amount: str, creation_date: str) -> str:
    canonical_amount = f"{Dezimal(loan_amount).val:.2f}"
    raw = f"{entity_id}|{canonical_amount}|{creation_date}"
    return hashlib.shake_128(raw.encode()).hexdigest(16)


def compute_investment_hash(
    entity_id: str, amount: str, start_date: str, name: str
) -> str:
    canonical_amount = f"{Dezimal(amount).val:.2f}"
    raw = f"{entity_id}|{canonical_amount}|{start_date}|{name}"
    return hashlib.shake_128(raw.encode()).hexdigest(16)


@dataclass
class Loan(BaseData):
    id: Optional[UUID]
    type: LoanType
    currency: str
    current_installment: Dezimal
    interest_rate: Dezimal
    loan_amount: Dezimal
    creation: date
    maturity: date
    principal_outstanding: Dezimal
    principal_paid: Optional[Dezimal] = None
    interest_type: InterestType = InterestType.FIXED
    installment_frequency: InstallmentFrequency = InstallmentFrequency.MONTHLY
    installment_interests: Optional[Dezimal] = None
    fixed_interest_rate: Optional[Dezimal] = None
    next_payment_date: Optional[date] = None
    euribor_rate: Optional[Dezimal] = None
    fixed_years: Optional[int] = None
    name: Optional[str] = None
    unpaid: Optional[Dezimal] = None
    hash: str = ""
    manual_data: Optional[ManualEntryData] = None
    source: DataSource = DataSource.REAL

    def __post_init__(self):
        self.principal_paid = self.loan_amount - self.principal_outstanding

    def compute_hash(self, entity_id: str) -> str:
        if not self.hash:
            creation_date = date(
                self.creation.year, self.creation.month, self.creation.day
            ).isoformat()
            self.hash = compute_loan_hash(
                entity_id, str(self.loan_amount), creation_date
            )
        return self.hash


class AssetType(str, Enum):
    EQUITY = "EQUITY"
    FIXED_INCOME = "FIXED_INCOME"
    MONEY_MARKET = "MONEY_MARKET"
    MIXED = "MIXED"
    OTHER = "OTHER"


class FundType(str, Enum):
    MUTUAL_FUND = "MUTUAL_FUND"
    PRIVATE_EQUITY = "PRIVATE_EQUITY"
    PENSION_FUND = "PENSION_FUND"


class EquityType(str, Enum):
    STOCK = "STOCK"
    ETF = "ETF"


@dataclass
class StockDetail(BaseData):
    id: Optional[UUID]
    name: str
    ticker: str
    isin: str
    shares: Dezimal
    market_value: Dezimal
    currency: str
    type: EquityType
    initial_investment: Optional[Dezimal] = None
    average_buy_price: Optional[Dezimal] = None
    market: str = ""
    subtype: Optional[str] = None
    info_sheet_url: Optional[str] = None
    manual_data: Optional[ManualEntryData] = None
    issuer: Optional[str] = None
    source: DataSource = DataSource.REAL

    def __post_init__(self):
        ii = self.initial_investment
        abp = self.average_buy_price
        shares = self.shares

        if ii is None and abp is not None and shares and shares != 0:
            self.initial_investment = abp * shares
        elif abp is None and ii is not None and shares and shares != 0:
            self.average_buy_price = ii / shares
        elif ii is None and abp is None:
            raise MissingFieldsError(["initial_investment", "average_buy_price"])


@dataclass
class FundPortfolio(BaseData):
    id: Optional[UUID]
    name: Optional[str] = None
    currency: Optional[str] = None
    initial_investment: Optional[Dezimal] = None
    market_value: Optional[Dezimal] = None
    account_id: Optional[UUID] = None
    account: Optional[Account] = None
    source: DataSource = DataSource.REAL


@dataclass
class FundDetail(BaseData):
    id: Optional[UUID]
    name: str
    isin: str
    market: Optional[str]
    shares: Dezimal
    market_value: Dezimal
    currency: str
    type: FundType
    initial_investment: Optional[Dezimal] = None
    average_buy_price: Optional[Dezimal] = None
    asset_type: Optional[AssetType] = None
    portfolio: Optional[FundPortfolio] = None
    info_sheet_url: Optional[str] = None
    manual_data: Optional[ManualEntryData] = None
    issuer: Optional[str] = None
    source: DataSource = DataSource.REAL

    def __post_init__(self):
        ii = self.initial_investment
        abp = self.average_buy_price
        shares = self.shares

        if ii is None and abp is not None and shares and shares != 0:
            self.initial_investment = abp * shares
        elif abp is None and ii is not None and shares and shares != 0:
            self.average_buy_price = ii / shares
        elif ii is None and abp is None:
            raise MissingFieldsError(["initial_investment", "average_buy_price"])


@dataclass
class FactoringDetail(BaseData):
    id: Optional[UUID]
    name: str
    amount: Dezimal
    currency: str
    interest_rate: Dezimal
    start: datetime
    maturity: date
    type: str
    state: str
    last_invest_date: Optional[datetime] = None
    profitability: Optional[Dezimal] = None
    late_interest_rate: Optional[Dezimal] = None
    gross_interest_rate: Optional[Dezimal] = None
    gross_late_interest_rate: Optional[Dezimal] = None
    manual_data: Optional[ManualEntryData] = None
    source: DataSource = DataSource.REAL

    def __post_init__(self):
        if self.gross_interest_rate is None:
            self.gross_interest_rate = self.interest_rate
        if (
            self.gross_late_interest_rate is None
            and self.late_interest_rate is not None
        ):
            self.gross_late_interest_rate = self.late_interest_rate
        if self.last_invest_date is None:
            self.last_invest_date = self.start
        if self.profitability is None:
            self.profitability = annualized_profitability(
                interest_rate=self.interest_rate,
                start_dt=self.start,
                maturity=self.maturity,
                late_interest_rate=self.late_interest_rate,
            )


@dataclass
class RealEstateCFDetail(BaseData):
    id: Optional[UUID]
    name: str
    amount: Dezimal
    pending_amount: Dezimal
    currency: str
    interest_rate: Dezimal
    start: datetime
    maturity: date
    type: str
    state: str
    business_type: str = ""
    last_invest_date: Optional[datetime] = None
    profitability: Optional[Dezimal] = None
    extended_maturity: Optional[date] = None
    extended_interest_rate: Optional[Dezimal] = None
    manual_data: Optional[ManualEntryData] = None
    source: DataSource = DataSource.REAL

    def __post_init__(self):
        if not self.last_invest_date:
            self.last_invest_date = self.start
        if self.profitability is None:
            self.profitability = annualized_profitability(
                interest_rate=self.interest_rate,
                start_dt=self.start,
                maturity=self.maturity,
                extended_maturity=self.extended_maturity,
                extended_interest_rate=self.extended_interest_rate,
            )


class AlternativeStructure(str, Enum):
    # a stake whose worth moves
    EQUITY = "EQUITY"
    # capital owed back, with interests
    LENDING = "LENDING"


class AlternativeCategory(str, Enum):
    STARTUP = "STARTUP"
    AUDIOVISUAL = "AUDIOVISUAL"
    ENERGY = "ENERGY"
    COLLECTIBLE = "COLLECTIBLE"
    OTHER = "OTHER"


def alternative_category(text: str) -> str:
    """One of the known categories, or the name the user gave to another one."""
    name = text.strip()
    if name.upper() in AlternativeCategory.__members__:
        return name.upper()
    return name or AlternativeCategory.OTHER.value


class AlternativeState(str, Enum):
    FUNDING = "FUNDING"
    ACTIVE = "ACTIVE"
    PARTIALLY_SOLD = "PARTIALLY_SOLD"
    LISTED = "LISTED"
    DISPUTE = "DISPUTE"
    SOLD = "SOLD"
    REPAID = "REPAID"
    FAILED = "FAILED"


class AlternativeInterestPayment(str, Enum):
    AT_MATURITY = "AT_MATURITY"
    MONTHLY = "MONTHLY"
    QUARTERLY = "QUARTERLY"
    SEMIANNUALLY = "SEMIANNUALLY"
    YEARLY = "YEARLY"


MONTHS_BETWEEN_PAYMENTS = {
    AlternativeInterestPayment.MONTHLY: 1,
    AlternativeInterestPayment.QUARTERLY: 3,
    AlternativeInterestPayment.SEMIANNUALLY: 6,
    AlternativeInterestPayment.YEARLY: 12,
}


class AlternativeValueSource(str, Enum):
    COST = "COST"
    VALUATION = "VALUATION"


@dataclass
class AlternativeInfo:
    """What a platform or the user tells about an alternative investment that is
    only shown, never used to work out what it is worth."""

    shares: Optional[Dezimal] = None
    # worth of the whole company, not of the stake
    entry_company_value: Optional[Dezimal] = None
    company_value: Optional[Dezimal] = None
    tax_relief: bool = False
    variable_interest: bool = False
    interest_payment: Optional[AlternativeInterestPayment] = None


@dataclass
class AlternativeValuation:
    """What a stake was worth on a day, as told by the user."""

    id: UUID
    entity_id: UUID
    asset_key: str
    date: date
    value: Dezimal
    # capital not recovered yet when it was valued, so what is put in or taken
    # out later moves the value
    pending_amount: Dezimal
    entity_account_id: Optional[UUID] = None
    note: Optional[str] = None


@dataclass
class AlternativeSnapshot:
    """An alternative investment as one saved position holds it."""

    entry_id: UUID
    date: date
    structure: AlternativeStructure
    currency: str
    amount: Dezimal
    pending_amount: Dezimal
    market_value: Dezimal
    value_source: AlternativeValueSource
    value_date: Optional[date] = None


@dataclass
class AlternativeDetail(BaseData):
    id: Optional[UUID]
    name: str
    structure: AlternativeStructure
    # an AlternativeCategory or any other name
    category: str
    amount: Dezimal
    currency: str
    start: datetime
    state: AlternativeState = AlternativeState.ACTIVE
    # capital not recovered yet
    pending_amount: Optional[Dezimal] = None
    market_value: Optional[Dezimal] = None
    value_source: AlternativeValueSource = AlternativeValueSource.COST
    value_date: Optional[date] = None
    last_invest_date: Optional[datetime] = None
    interest_rate: Optional[Dezimal] = None
    maturity: Optional[date] = None
    profitability: Optional[Dezimal] = None
    info: Optional[AlternativeInfo] = None
    # follows the investment through snapshots, whose entry ids change
    key: Optional[str] = None
    # when it ended; what is still held never ended
    ended: Optional[datetime] = None
    valuations: list[AlternativeValuation] = field(default_factory=list)
    manual_data: Optional[ManualEntryData] = None
    source: DataSource = DataSource.REAL

    def __post_init__(self):
        self.category = alternative_category(self.category)
        if self.pending_amount is None:
            self.pending_amount = self.amount
        if self.last_invest_date is None:
            self.last_invest_date = self.start
        if self.market_value is None or self.structure == AlternativeStructure.LENDING:
            self.market_value = self.pending_amount
        if self.market_value != self.pending_amount:
            self.value_source = AlternativeValueSource.VALUATION
        if self.profitability is None and self.interest_rate is not None:
            self.profitability = annualized_profitability(
                interest_rate=self.interest_rate,
                start_dt=self.start,
                maturity=self.maturity,
            )

    @property
    def _months_between_payments(self) -> Optional[int]:
        if self.info is None or self.interest_rate is None:
            return None
        return MONTHS_BETWEEN_PAYMENTS.get(self.info.interest_payment)

    @property
    def interest_at_maturity(self) -> Dezimal:
        """All the interest of a loan, or only its last payment when it is paid
        along the way."""
        total = self.pending_amount * (self.profitability or Dezimal(0))
        months = self._months_between_payments
        if months is None:
            return total
        payment = self.pending_amount * self.interest_rate * Dezimal(months)
        return min(payment / Dezimal(12), total)

    def interest_since(self, day: date) -> Dezimal:
        """The interest of a loan still to be collected on a day."""
        total = self.pending_amount * (self.profitability or Dezimal(0))
        if self._months_between_payments is None or not self.maturity:
            return total
        days = max((self.maturity - day).days, 0)
        to_come = self.pending_amount * self.interest_rate * Dezimal(days)
        return min(to_come / Dezimal(365), total)


@dataclass
class Deposit(BaseData):
    id: Optional[UUID]
    name: str
    amount: Dezimal
    currency: str
    interest_rate: Dezimal
    creation: datetime
    maturity: date
    expected_interests: Optional[Dezimal] = None
    source: DataSource = DataSource.REAL

    def __post_init__(self):
        if self.expected_interests is None and self.amount is not None:
            days = max((self.maturity - self.creation.date()).days, 0)
            self.expected_interests = round(
                self.amount * self.interest_rate * Dezimal(days) / Dezimal(365), 2
            )


@dataclass
class CryptoCurrencyPosition(BaseData):
    id: Optional[UUID]
    symbol: str
    amount: Dezimal
    type: CryptoCurrencyType
    name: Optional[str] = None
    crypto_asset: Optional[CryptoAsset] = None
    market_value: Optional[Dezimal] = None
    currency: Optional[str] = None
    contract_address: Optional[str] = None
    initial_investment: Optional[Dezimal] = None
    average_buy_price: Optional[Dezimal] = None
    investment_currency: Optional[str] = None
    chain: Optional[str] = None
    protocol: Optional[str] = None
    position_type: CryptoPositionType = CryptoPositionType.HOLDING
    icon_url: Optional[str] = None
    source: DataSource = DataSource.REAL

    def __post_init__(self):
        ii = self.initial_investment
        abp = self.average_buy_price
        amount = self.amount

        if ii is not None or abp is not None:
            if not self.investment_currency:
                raise MissingFieldsError(["investment_currency"])

        if ii is None and abp is not None and amount and amount != 0:
            self.initial_investment = abp * amount
        elif abp is None and ii is not None and amount and amount != 0:
            self.average_buy_price = ii / amount


def same_coin(one: CryptoCurrencyPosition, other: CryptoCurrencyPosition) -> bool:
    """Told by what identifies a coin: its contract, or else the id a provider
    knows it by, and only without either its symbol, which others may share."""
    contract = normalize_contract_address(one.contract_address)
    if contract != normalize_contract_address(other.contract_address):
        return False
    if contract is not None:
        return True
    ids = (one.crypto_asset.external_ids if one.crypto_asset else None) or {}
    other_ids = (other.crypto_asset.external_ids if other.crypto_asset else None) or {}
    shared = [provider for provider in ids if provider in other_ids]
    if shared:
        return any(ids[provider] == other_ids[provider] for provider in shared)
    return (one.symbol or "").upper() == (other.symbol or "").upper()


@dataclass
class CryptoCurrencyWallet(BaseData):
    id: Optional[UUID] = None
    addresses: list[str] = field(default_factory=list)
    name: Optional[str] = None
    assets: list[CryptoCurrencyPosition] = field(default_factory=list)
    address_source: Optional[AddressSource] = None
    hd_wallet: Optional[HDWallet] = None


class CryptoInitialInvestmentType(str, Enum):
    CRYPTO = "CRYPTO"
    TOKEN = "TOKEN"


@dataclass
class CryptoInitialInvestment(BaseData):
    wallet_connection_id: UUID
    symbol: str
    type: CryptoInitialInvestmentType
    initial_investment: Optional[Dezimal]
    average_buy_price: Optional[Dezimal]
    investment_currency: str
    currency: str


class DerivativeContractType(str, Enum):
    PERPETUAL = "PERPETUAL"
    FUTURES = "FUTURES"
    KNOCK_OUT = "KNOCK_OUT"
    FACTOR = "FACTOR"
    WARRANT = "WARRANT"
    OPTIONS = "OPTIONS"
    CFD = "CFD"
    OTHER = "OTHER"


class PositionDirection(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"


class MarginType(str, Enum):
    CROSS = "CROSS"
    ISOLATED = "ISOLATED"


@dataclass
class DerivativeDetail(BaseData):
    id: Optional[UUID]
    symbol: str
    underlying_asset: ProductType
    contract_type: DerivativeContractType
    direction: PositionDirection
    size: Dezimal
    entry_price: Dezimal
    currency: str
    mark_price: Optional[Dezimal] = None
    market_value: Optional[Dezimal] = None
    unrealized_pnl: Optional[Dezimal] = None
    leverage: Optional[Dezimal] = None
    margin: Optional[Dezimal] = None
    margin_type: Optional[MarginType] = None
    liquidation_price: Optional[Dezimal] = None
    isin: Optional[str] = None
    strike_price: Optional[Dezimal] = None
    knock_out_price: Optional[Dezimal] = None
    ratio: Optional[Dezimal] = None
    issuer: Optional[str] = None
    underlying_symbol: Optional[str] = None
    underlying_isin: Optional[str] = None
    expiry: Optional[date] = None
    name: Optional[str] = None
    initial_investment: Optional[Dezimal] = None
    source: DataSource = DataSource.REAL


@dataclass
class MarketForecastDetail(BaseData):
    id: Optional[UUID]
    size: Dezimal
    entry_price: Dezimal
    currency: str
    mark_price: Optional[Dezimal] = None
    market_value: Optional[Dezimal] = None
    unrealized_pnl: Optional[Dezimal] = None
    expiry: Optional[date] = None
    name: Optional[str] = None
    initial_investment: Optional[Dezimal] = None
    market_key: Optional[str] = None
    event_key: Optional[str] = None
    outcome_key: Optional[str] = None
    market_url: Optional[str] = None
    icon_url: Optional[str] = None
    outcome: Optional[str] = None
    source: DataSource = DataSource.REAL


@dataclass
class CreditDetail(BaseData):
    id: Optional[UUID]
    currency: str
    credit_limit: Dezimal
    drawn_amount: Dezimal
    interest_rate: Dezimal
    name: Optional[str] = None
    pledged_amount: Optional[Dezimal] = None
    creation: Optional[date] = None
    source: DataSource = DataSource.REAL

    @property
    def available_amount(self) -> Dezimal:
        return self.credit_limit - self.drawn_amount


@dataclass
class Commodity(BaseData, CommodityRegister):
    id: UUID = field(default_factory=UUID)


@dataclass
class Crowdlending(BaseData):
    id: UUID
    total: Optional[Dezimal]
    weighted_interest_rate: Optional[Dezimal]
    currency: str
    distribution: Optional[dict] = None
    entries: Optional[list] = None


@dataclass
class Accounts:
    entries: List[Account]


@dataclass
class Cards:
    entries: List[Card]


@dataclass
class Loans:
    entries: List[Loan]


@dataclass
class StockInvestments:
    entries: List[StockDetail]


@dataclass
class FundInvestments:
    entries: List[FundDetail]


@dataclass
class FundPortfolios:
    entries: List[FundPortfolio]


@dataclass
class FactoringInvestments:
    entries: List[FactoringDetail]


@dataclass
class RealEstateCFInvestments:
    entries: List[RealEstateCFDetail]


@dataclass
class AlternativeInvestments:
    entries: List[AlternativeDetail]


@dataclass
class Deposits:
    entries: List[Deposit]


@dataclass
class CryptoCurrencies:
    entries: List[CryptoCurrencyWallet]


@dataclass
class Commodities:
    entries: List[Commodity]


@dataclass
class Credits:
    entries: List[CreditDetail]


@dataclass
class DerivativePositions:
    entries: List[DerivativeDetail]


@dataclass
class MarketForecastPositions:
    entries: List[MarketForecastDetail]


ProductPosition = Union[
    Accounts,
    Cards,
    Loans,
    StockInvestments,
    FundInvestments,
    FundPortfolios,
    FactoringInvestments,
    RealEstateCFInvestments,
    Deposits,
    Crowdlending,
    CryptoCurrencies,
    Commodities,
    Credits,
    DerivativePositions,
    MarketForecastPositions,
    AlternativeInvestments,
]

ProductPositions = dict[ProductType, ProductPosition]


@dataclass
class GlobalPosition:
    id: UUID
    entity: Entity
    date: Optional[datetime] = None
    products: ProductPositions = field(default_factory=dict)
    source: DataSource = DataSource.REAL
    entity_account_id: Optional[UUID] = None

    def __post_init__(self):
        if self.date is None:
            self.date = datetime.now(tzlocal())


@dataclass(config=ConfigDict(arbitrary_types_allowed=True))
class UnreadProduct:
    """A product with investments that could not be read. What is stored of it is
    kept, but for the ones in ``read``: those were, and may have ended."""

    product_type: ProductType
    error: Exception
    read: set[str] = field(default_factory=set)


@dataclass
class PartialPosition(GlobalPosition):
    unread: list[UnreadProduct] = field(default_factory=list)


@dataclass
class HistoricalPosition:
    positions: ProductPositions
    unread: list[UnreadProduct] = field(default_factory=list)


@dataclass
class EntitiesPosition:
    positions: dict[str, list[GlobalPosition]]


@dataclass
class PositionQueryRequest:
    entities: Optional[list[UUID]] = None
    excluded_entities: Optional[list[UUID]] = None
    real: Optional[bool] = None
    products: Optional[list[ProductType]] = None


@dataclass
class CryptoEntityDetails:
    provider_asset_id: str
    provider: ExternalIntegrationId


@dataclass
class UpdatePositionRequest:
    products: ProductPositions
    entity_id: Optional[UUID] = None
    new_entity_name: Optional[str] = None
    new_entity_icon_url: Optional[str] = None
    net_crypto_entity_details: Optional[CryptoEntityDetails] = None
    create_investment_txs: bool = True
    # entries removed by this save whose transactions go with them
    discard_transactions_of: list[UUID] = field(default_factory=list)
    # removed entries that never existed, so they leave the history too
    entries_added_by_mistake: list[UUID] = field(default_factory=list)
    # per entry choices, aligned by position with the entries of each product
    entry_options: dict[ProductType, list[Optional[ManualEntryOptions]]] = field(
        default_factory=dict
    )

    def options_for(
        self, product_type: ProductType, index: int
    ) -> Optional[ManualEntryOptions]:
        options = self.entry_options.get(product_type) or []
        return options[index] if index < len(options) else None


@dataclass
class SaveAlternativeValuationRequest:
    entity_id: UUID
    key: str
    date: date
    value: Dezimal
    entity_account_id: Optional[UUID] = None
    note: Optional[str] = None


@dataclass
class ManualTransactionChanges:
    created: list[UUID]
    updated: list[UUID]
    deleted: list[UUID]

    @classmethod
    def empty(cls) -> "ManualTransactionChanges":
        return cls(created=[], updated=[], deleted=[])

    def extend(self, other: "ManualTransactionChanges") -> None:
        self.created.extend(other.created)
        self.updated.extend(other.updated)
        self.deleted.extend(other.deleted)


@dataclass
class UpdatePositionResult:
    entity_id: UUID
    transactions: ManualTransactionChanges


@dataclass
class SavedHolding:
    """A holding as a save of the hand-kept position shows it that day. Saves
    of several days can show the same entry."""

    entry_id: UUID
    position_id: UUID
    day: date
    shares: Dezimal
    cost: Dezimal
    market_value: Dezimal
    currency: str


@dataclass
class ManualPositionData:
    entry_id: UUID
    global_position_id: UUID
    product_type: ProductType
    data: ManualEntryData
