import pytest

from domain.exception.exceptions import InvalidPassword, InvalidUsername
from domain.user_login import validate_new_password, validate_username


@pytest.mark.parametrize("username", ["ab", "Alice_01", "a-b.c", "$€#"])
def test_accepts_valid_usernames(username):
    validate_username(username)


@pytest.mark.parametrize(
    "username", ["", "a", "two words", "ñandú", "alice\n", "a@b.c"]
)
def test_rejects_invalid_usernames(username):
    with pytest.raises(InvalidUsername):
        validate_username(username)


@pytest.mark.parametrize(
    "password",
    [
        "Password123!",
        "12345678",
        '®h-R-:Ç9>"µËr#»]',
        "contraseñaLarga",
        "парольдлинный",
        "密码密码密码密码",
        "🔑🔑🔑🔑🔑🔑🔑🔑",
        "it's-a-'key'",
        "Password1';--",
    ],
)
def test_accepts_any_visible_character(password):
    validate_new_password(password)


@pytest.mark.parametrize(
    "password", [None, "", "short", "1234567", "ñññññññ", "🔑🔑🔑🔑"]
)
def test_rejects_short_passwords(password):
    with pytest.raises(InvalidPassword, match="at least 8 characters"):
        validate_new_password(password)


@pytest.mark.parametrize(
    "character",
    [
        " ",
        "\t",
        "\n",
        "\r",
        "\x00",
        "\x7f",
        "\u00a0",
        "\u00ad",
        "\u200b",
        "\u200d",
        "\u2028",
        "\u2029",
        "\u3000",
        "\ufeff",
        "\ud800",
    ],
)
@pytest.mark.parametrize("template", ["{}password", "pass{}word", "password{}", "{}"])
def test_rejects_spaces_and_invisible_characters(template, character):
    with pytest.raises(InvalidPassword, match="spaces or invisible characters"):
        validate_new_password(template.format(character))
