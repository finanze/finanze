from dataclasses import field
from datetime import datetime
from enum import Enum
from typing import Optional
from uuid import UUID

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from domain.native_entity import EntityCredentials
from domain.public_keychain import PublicKeychain
from domain.status import FeatureFlags


class LoginConfirmationType(str, Enum):
    IN_APP = "IN_APP"
    AUTHENTICATOR = "AUTHENTICATOR"
    CHALLENGE = "CHALLENGE"


class ChallengeType(str, Enum):
    RECAPTCHA = "RECAPTCHA"
    AWSWAF = "AWSWAF"


class LoginResultCode(str, Enum):
    # Success
    CREATED = "CREATED"
    RESUMED = "RESUMED"

    # Cooldown
    COOLDOWN = "COOLDOWN"

    # Flow deferral
    CODE_REQUESTED = "CODE_REQUESTED"
    MANUAL_LOGIN = "MANUAL_LOGIN"

    # Flow not completed (expected)
    NOT_LOGGED = "NOT_LOGGED"

    # Bad user input
    INVALID_CODE = "INVALID_CODE"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"

    # Other unexpected-unsuccessful-controlled results
    CURRENTLY_UNAVAILABLE = "CURRENTLY_UNAVAILABLE"
    BLOCKED = "BLOCKED"

    # Not setup
    NO_CREDENTIALS_AVAILABLE = "NO_CREDENTIALS_AVAILABLE"

    # Error
    LOGIN_REQUIRED = "LOGIN_REQUIRED"
    UNEXPECTED_ERROR = "UNEXPECTED_LOGIN_ERROR"


@dataclass
class EntitySession:
    creation: datetime
    expiration: Optional[datetime]
    payload: dict


@dataclass
class EntityLoginResult:
    code: LoginResultCode
    message: Optional[str] = None
    details: Optional[dict] = None
    confirmation_type: Optional[LoginConfirmationType] = None
    challenge_type: Optional[ChallengeType] = None
    process_id: Optional[str] = None
    session: Optional[EntitySession] = None
    entity_account_id: Optional[UUID] = None


@dataclass
class TwoFactor:
    code: Optional[str] = None
    process_id: Optional[str] = None
    token: Optional[str] = None


@dataclass
class LoginOptions:
    avoid_new_login: bool = False
    force_new_session: bool = False
    remember_device: bool = False


@dataclass
class EntityLoginRequest:
    entity_id: UUID
    credentials: EntityCredentials
    two_factor: Optional[TwoFactor] = None
    options: Optional[LoginOptions] = field(default_factory=LoginOptions)
    entity_account_id: Optional[UUID] = None
    account_name: Optional[str] = None


@dataclass(config=ConfigDict(arbitrary_types_allowed=True))
class EntityLoginParams:
    credentials: EntityCredentials
    keychain: PublicKeychain
    two_factor: Optional[TwoFactor] = None
    options: Optional[LoginOptions] = field(default_factory=LoginOptions)
    session: Optional[EntitySession] = None
    feature_flags: Optional[FeatureFlags] = None


@dataclass
class EntityDisconnectRequest:
    entity_account_id: UUID
