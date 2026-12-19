"""Tests for T2–T3: parse_datetime, parse_date, parse_weight, normalize_phone."""
import datetime as dt

import pytest

from shipfast.parsing import normalize_phone, parse_date, parse_datetime, parse_weight


def test_datetime_local_formats():
    assert parse_datetime("2026-11-03 14:22") == dt.datetime(2026, 11, 3, 14, 22)
    assert parse_datetime("2026-11-03 14:22:05") == dt.datetime(2026, 11, 3, 14, 22, 5)
    assert parse_datetime("2026-11-03T09:22:05Z") == dt.datetime(2026, 11, 3, 14, 22, 5)
    assert parse_datetime("2026-11-03T14:22") == dt.datetime(2026, 11, 3, 14, 22)
    assert parse_datetime("03.11.2026 14:22") == dt.datetime(2026, 11, 3, 14, 22)
    assert parse_datetime("03.11.2026 14:22:30") == dt.datetime(2026, 11, 3, 14, 22, 30)
    assert parse_datetime("11/05/2026 08:30") == dt.datetime(2026, 11, 5, 8, 30)
    assert parse_datetime("  2026-11-03 14:22  ") == dt.datetime(2026, 11, 3, 14, 22)


def test_datetime_offset_conversion():
    # 09:22:05+03:00 -> UTC 06:22:05 -> Tashkent 11:22:05
    assert parse_datetime("2026-11-03T09:22:05+03:00") == dt.datetime(2026, 11, 3, 11, 22, 5)
    assert parse_datetime("2026-10-30T11:37:00+03:00") == dt.datetime(2026, 10, 30, 13, 37)
    # already +05:00 -> no shift
    assert parse_datetime("2026-11-03T09:22:05+05:00") == dt.datetime(2026, 11, 3, 9, 22, 5)


def test_datetime_epoch_seconds():
    # 1000000000 = 2001-09-09 01:46:40 UTC -> Tashkent 06:46:40
    assert parse_datetime("1000000000") == dt.datetime(2001, 9, 9, 6, 46, 40)
    assert parse_datetime(1795879181) is not None  # int input accepted


def test_datetime_empty():
    assert parse_datetime(None) is None
    assert parse_datetime("") is None
    assert parse_datetime("   ") is None


def test_datetime_invalid():
    for bad in ("31.11.2026 10:00", "2026-11-03", "nonsense", "2026-13-01 10:00", "12345678"):
        with pytest.raises(ValueError):
            parse_datetime(bad)


def test_parse_date():
    assert parse_date("2026-11-03") == dt.date(2026, 11, 3)
    assert parse_date("03.11.2026") == dt.date(2026, 11, 3)
    assert parse_date("11/05/2026") == dt.date(2026, 11, 5)
    assert parse_date("") is None
    assert parse_date(None) is None
    with pytest.raises(ValueError):
        parse_date("31.11.2026")
    with pytest.raises(ValueError):
        parse_date("2026-13-01")


def test_parse_weight():
    assert parse_weight("1.5") == 1.5
    assert parse_weight("1,5") == 1.5
    assert parse_weight("2.25 kg") == 2.25
    assert parse_weight("1500g") == 1.5
    assert parse_weight("0.7KG") == 0.7
    assert parse_weight("2.25 KG") == 2.25
    assert parse_weight("") is None
    assert parse_weight(None) is None


def test_parse_weight_invalid():
    for bad in ("abc", "1.2.3", "-1.5", "kg", "1,5,5"):
        with pytest.raises(ValueError):
            parse_weight(bad)


def test_normalize_phone():
    assert normalize_phone("+998 90 123 45 67") == "+998901234567"
    assert normalize_phone("90-123-45-67") == "+998901234567"
    assert normalize_phone("8 90 123-45-67") == "+998901234567"
    assert normalize_phone("998901234567") == "+998901234567"
    assert normalize_phone("n/a") is None
    assert normalize_phone("") is None
    assert normalize_phone(None) is None
    assert normalize_phone("12345") is None       # too few digits
    assert normalize_phone("12345678901") is None  # 11 digits
    assert normalize_phone("1234567890") is None   # 10 digits, not starting with 8