import re
import unicodedata
from typing import Optional

from pydantic.dataclasses import dataclass

from domain.exception.exceptions import InvalidPassword, InvalidUsername

USERNAME_PATTERN = re.compile(r"[a-zA-Z0-9_\-.$€#]{2,}")

MIN_PASSWORD_LENGTH = 8

# Unicode categories of spaces, line breaks, control and zero-width characters
_FORBIDDEN_PASSWORD_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp", "Zs"})


@dataclass
class LoginRequest:
    username: str
    password: Optional[str] = None
    guest: bool = False
    remember: bool = False


@dataclass
class LoginResult:
    session_token: Optional[str] = None


@dataclass
class ChangePasswordRequest:
    username: str
    old_password: str
    new_password: str


def validate_username(username: str) -> None:
    if not USERNAME_PATTERN.fullmatch(username):
        raise InvalidUsername()


def validate_new_password(password: Optional[str]) -> None:
    password = password or ""
    if any(unicodedata.category(c) in _FORBIDDEN_PASSWORD_CATEGORIES for c in password):
        raise InvalidPassword("Password cannot contain spaces or invisible characters")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise InvalidPassword(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters"
        )
