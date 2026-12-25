from dataclasses import field
from enum import Enum
from typing import Optional
from uuid import UUID

from domain.auto_contributions import AutoContributions
from domain.entity import Feature
from domain.fetch_pointer import FetchPointerContext
from domain.entity_login import (
    LoginConfirmationType,
    LoginOptions,
    LoginResultCode,
    TwoFactor,
)
from domain.global_position import GlobalPosition
from domain.historic import Historic
from domain.transactions import BaseInvestmentTx, Transactions
from pydantic.dataclasses import dataclass


class FetchResultCode(str, Enum):
    # Success
    COMPLETED = "COMPLETED"
    PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED"

    # Cooldown
    COOLDOWN = "COOLDOWN"

    # Bad user input
    FEATURE_NOT_SUPPORTED = "FEATURE_NOT_SUPPORTED"

    # External entities
    LINK_EXPIRED = "LINK_EXPIRED"
    NO_SHARED_ACCOUNTS = "NO_SHARED_ACCOUNTS"
    REMOTE_FAILED = "REMOTE_FAILED"
    INCOMPLETE_DATA = "INCOMPLETE_DATA"

    # Login related codes
    CODE_REQUESTED = "CODE_REQUESTED"
    MANUAL_LOGIN = "MANUAL_LOGIN"
    NOT_LOGGED = "NOT_LOGGED"
    INVALID_CODE = "INVALID_CODE"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    NO_CREDENTIALS_AVAILABLE = "NO_CREDENTIALS_AVAILABLE"
    NOT_CONNECTED = "NOT_CONNECTED"
    LOGIN_REQUIRED = "LOGIN_REQUIRED"
    CURRENTLY_UNAVAILABLE = "CURRENTLY_UNAVAILABLE"
    BLOCKED = "BLOCKED"
    UNEXPECTED_LOGIN_ERROR = "UNEXPECTED_LOGIN_ERROR"


class FetchStage(str, Enum):
    MAIN = "MAIN"
    TWO_FACTOR_OLD_TXS = "TWO_FACTOR_OLD_TXS"


@dataclass
class FetchOptions:
    deep: bool = False
    pointer_context: Optional[FetchPointerContext] = None
    two_factor_old_txs: bool = False
    stage: FetchStage = FetchStage.MAIN
    stored_investment_txs: list[BaseInvestmentTx] = field(default_factory=list)


@dataclass
class FetchRequest:
    features: list[Feature]
    entity_id: Optional[UUID] = None
    entity_account_id: Optional[UUID] = None
    two_factor: Optional[TwoFactor] = None
    login_options: Optional[LoginOptions] = field(default_factory=LoginOptions)
    fetch_options: Optional[FetchOptions] = field(default_factory=FetchOptions)
    credentials: Optional[dict] = None


@dataclass
class FetchedData:
    position: Optional[GlobalPosition] = None
    auto_contributions: Optional[AutoContributions] = None
    transactions: Optional[Transactions] = None
    historic: Optional[Historic] = None


@dataclass
class FetchResult:
    code: FetchResultCode
    data: Optional[FetchedData | list[FetchedData]] = None
    details: Optional[dict] = None
    confirmation_type: Optional[LoginConfirmationType] = None


FETCH_BAD_LOGIN_CODES = {
    LoginResultCode.COOLDOWN: FetchResultCode.COOLDOWN,
    LoginResultCode.INVALID_CODE: FetchResultCode.INVALID_CODE,
    LoginResultCode.INVALID_CREDENTIALS: FetchResultCode.INVALID_CREDENTIALS,
    LoginResultCode.LOGIN_REQUIRED: FetchResultCode.LOGIN_REQUIRED,
    LoginResultCode.MANUAL_LOGIN: FetchResultCode.MANUAL_LOGIN,
    LoginResultCode.NO_CREDENTIALS_AVAILABLE: FetchResultCode.NO_CREDENTIALS_AVAILABLE,
    LoginResultCode.CURRENTLY_UNAVAILABLE: FetchResultCode.CURRENTLY_UNAVAILABLE,
    LoginResultCode.BLOCKED: FetchResultCode.BLOCKED,
    LoginResultCode.UNEXPECTED_ERROR: FetchResultCode.UNEXPECTED_LOGIN_ERROR,
    LoginResultCode.NOT_LOGGED: FetchResultCode.NOT_LOGGED,
}
