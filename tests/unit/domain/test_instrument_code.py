import pytest

from domain.instrument_code import instrument_code, is_isin


@pytest.mark.parametrize(
    "isin", ["US0378331005", "ES0144580Y14", "IE00B4L5Y983", "GB0002634946"]
)
def test_knows_an_isin_by_its_check_digit(isin):
    assert is_isin(isin)
    assert not is_isin(isin[:-1] + str((int(isin[-1]) + 1) % 10))


@pytest.mark.parametrize(
    ("value", "code"),
    [
        (" us0378331005 ", "US0378331005"),
        ("N5396", "N5396"),
        ("N539", None),
        ("AAPL", None),
        ("037833100", None),
        ("IE00MANUAL01", None),
        ("", None),
        (None, None),
    ],
)
def test_takes_isins_and_pension_plans_only(value, code):
    assert instrument_code(value) == code
