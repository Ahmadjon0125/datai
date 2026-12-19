"""Tests for T1: parse_amount — rules from DATASET.md section 5 (Money)."""
import pytest
from decimal import Decimal

from shipfast.parsing import parse_amount


@pytest.mark.parametrize("raw,expected", [
    # Examples straight from DATASET.md §5.
    ("1 250,50", Decimal("1250.50")),
    ("$12.50", Decimal("12.50")),
    ("98 000 so'm", Decimal("98000.00")),
    # Decimal separator (one kind, 1-2 digits after it).
    ("12,50", Decimal("12.50")),
    ("12,5", Decimal("12.50")),
    ("12.5", Decimal("12.50")),
    # Thousands separator (exactly 3 digits after, or repeated).
    ("125,000", Decimal("125000.00")),
    ("1.250.000", Decimal("1250000.00")),
    ("12.500", Decimal("12500.00")),      # exactly 3 digits after -> thousands
    ("125000", Decimal("125000.00")),     # plain integer
    # Both kinds: whichever comes last is the decimal separator.
    ("1,250.50", Decimal("1250.50")),
    ("1.250,50", Decimal("1250.50")),
    # Sign.
    ("-12,50", Decimal("-12.50")),
    ("-1250", Decimal("-1250.00")),
    # Whitespace variants and currency tokens.
    ("  12,50  ", Decimal("12.50")),
    ("12\u00a0000", Decimal("12000.00")),     # NBSP
    ("12\u202f500", Decimal("12500.00")),     # narrow NBSP
    ("12\u2009500", Decimal("12500.00")),     # thin space
    ("12,50 UZS", Decimal("12.50")),
    ("usd 12", Decimal("12.00")),
    ("SO'M 98 000", Decimal("98000.00")),
    ("$ -12,5", Decimal("-12.50")),
])
def test_valid(raw, expected):
    assert parse_amount(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "-", "n/a", "NA", "Na", "null", "NONE", "None"])
def test_empty_tokens_return_none(raw):
    assert parse_amount(raw) is None


def test_none_returns_none():
    assert parse_amount(None) is None


def test_non_string_inputs_accepted():
    assert parse_amount(1250) == Decimal("1250.00")
    assert parse_amount(-12) == Decimal("-12.00")
    assert parse_amount(Decimal("12.50")) == Decimal("12.50")
    assert parse_amount(Decimal("12.5")) == Decimal("12.50")


@pytest.mark.parametrize("raw", [
    "12,5000",        # 4 digits after single separator -> neither rule applies
    "1.234,567",       # both kinds, decimal part has 3 digits
    "12.500.00",        # later group not exactly 3 digits
    "12,,50",          # empty group
    "1,250,50",        # group of 2 digits
    "12.50.50",        # group of 2 digits
    "12a,50",         # non-digit in integer part
    "abc",            # pure garbage
])
def test_invalid_strings_raise(raw):
    with pytest.raises(ValueError):
        parse_amount(raw)


def test_bool_and_float_rejected():
    with pytest.raises(ValueError):
        parse_amount(True)
    with pytest.raises(ValueError):
        parse_amount(12.5)  # float is not an accepted input type


def test_decimal_with_too_many_places_rejected():
    with pytest.raises(ValueError):
        parse_amount(Decimal("12.505"))


def test_result_has_two_decimals():
    r = parse_amount("12,5")
    assert r == Decimal("12.50")
    assert r.as_tuple().exponent == -2  # exactly two decimal places