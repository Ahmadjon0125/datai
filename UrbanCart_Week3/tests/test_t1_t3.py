"""Our own tests for T1-T3. They use small temporary folders, not the visible dataset."""
import datetime as dt
from decimal import Decimal

import pytest

from urbancart import files, parsing

DAY = dt.date(2026, 12, 5)


@pytest.fixture
def landing(tmp_path):
    (tmp_path / "sales" / "2026-12-05").mkdir(parents=True)
    (tmp_path / "stores.csv").write_text(
        "store_id,name,city,opened_on,closed_on\n"
        "S03,C,Tashkent,2026-12-05,\n"              # opens on DAY
        "S01,A,Tashkent,2025-01-01,\n"
        "S02,B,Tashkent,2025-01-01,2026-12-06\n"    # DAY is its last open day
        "S04,D,Tashkent,2025-01-01,2026-12-05\n"    # already closed on DAY
        "S05,E,Tashkent,2026-12-06,\n",             # opens the day after
        encoding="utf-8")
    return tmp_path


def add(landing, name, text="header\n"):
    (landing / "sales" / "2026-12-05" / name).write_text(text, encoding="utf-8")


def names(landing):
    return {store: path.name for store, path in files.list_sales_files(landing, DAY).items()}


# ---------------------------------------------------------------- T1
def test_missing_folder(landing):
    assert files.list_sales_files(landing, dt.date(2030, 1, 1)) == {}


def test_highest_version_is_compared_as_a_number(landing):
    for name in ("S01.csv", "S01_v2.csv", "S01_v9.csv", "S01_v10.csv"):
        add(landing, name)
    assert names(landing) == {"S01": "S01_v10.csv"}


def test_empty_new_version_falls_back_to_the_old_one(landing):
    add(landing, "S01.csv")
    add(landing, "S01_v2.csv", "")
    add(landing, "S02.csv", "")
    assert names(landing) == {"S01": "S01.csv"}


def test_part_file_falls_back_to_the_old_version(landing):
    add(landing, "S01.csv")
    add(landing, "S01_v2.csv.part")
    assert names(landing) == {"S01": "S01.csv"}


def test_other_files_are_ignored(landing):
    for name in (".DS_Store", "README.txt", "S01.csv.bak", "S01_copy.csv", "stores.csv"):
        add(landing, name)
    assert names(landing) == {}


def test_names_are_case_insensitive(landing):
    add(landing, "s05.csv")
    add(landing, "s01_V2.CSV")
    assert names(landing) == {"S01": "s01_V2.CSV", "S05": "s05.csv"}


# ---------------------------------------------------------------- T2
def test_expected_stores_open_and_close_days(landing):
    assert files.expected_stores(landing, DAY) == ["S01", "S02", "S03"]


def test_sales_ready_counts_only_expected_stores(landing):
    add(landing, "S01.csv")
    add(landing, "S04.csv")                         # closed store: doesn't count
    assert files.sales_ready(landing, DAY, 0.5) is False
    add(landing, "S02.csv")
    assert files.sales_ready(landing, DAY, 0.5) is True
    assert files.sales_ready(landing, DAY, 2 / 3) is True       # exactly the minimum
    assert files.sales_ready(landing, DAY, 1.0) is False


def test_sales_ready_when_no_store_is_expected(landing):
    assert files.sales_ready(landing, dt.date(2020, 1, 1), 1.0) is True


# ---------------------------------------------------------------- T3
def test_sold_at_with_another_offset():
    got = parsing.parse_sold_at("2026-12-05T23:30:00-02:00")
    assert got.isoformat() == "2026-12-06T06:30:00+05:00"


@pytest.mark.parametrize("text", [
    "", " ", "2026-12-05", "2026-13-05 10:00:00", "31.11.2026 10:00:00", "2026-12-05 25:00:00",
    "2026-12-5 1:02:03", "12/05/2026 10:00:00", "2026-12-05 14:40:47 ", "2026-12-05T10:00:00+99:00",
])
def test_bad_sold_at(text):
    with pytest.raises(ValueError):
        parsing.parse_sold_at(text)


def test_business_date_converts_utc_first():
    # 23:30 UTC = 04:30 the next day in Tashkent, so a new business day has started
    assert parsing.business_date_of(parsing.parse_sold_at("2026-12-05T22:59:59Z")) == DAY
    assert parsing.business_date_of(parsing.parse_sold_at("2026-12-05T23:30:00Z")) == dt.date(2026, 12, 6)
    utc = dt.datetime(2026, 12, 5, 23, 30, tzinfo=dt.timezone.utc)
    assert parsing.business_date_of(utc) == dt.date(2026, 12, 6)


@pytest.mark.parametrize("text", [
    "", "-", "abc", " 5", "5 ", "5\n", "1 000", "1,000.50", ".5", "5.", "+5", "1e3", "NaN", "Infinity", "--2",
])
def test_bad_decimal(text):
    with pytest.raises(ValueError):
        parsing.parse_decimal(text)


def test_qty():
    assert parsing.parse_qty("-2", "pcs") == Decimal("-2")
    assert parsing.parse_qty("-0,848", "kg") == Decimal("-0.848")
    for text, unit in (("0", "pcs"), ("0.000", "kg"), ("-1.5", "pcs"), ("x", "kg")):
        with pytest.raises(ValueError):
            parsing.parse_qty(text, unit)


def test_price():
    assert parsing.parse_price("12500,50") == Decimal("12500.50")
    for text in ("0", "-100", "", "abc"):
        with pytest.raises(ValueError):
            parsing.parse_price(text)


def test_discount():
    for text in ("0.15", "0,15", "15%"):
        assert parsing.parse_discount(text) == Decimal("0.15")
    assert parsing.parse_discount("12,5%") == Decimal("0.125")
    assert parsing.parse_discount("0%") == 0
    for text in ("1", "1.5", "-0.1", "100%", "120%", "-5%", "%", "15 %", "abc"):
        with pytest.raises(ValueError):
            parsing.parse_discount(text)
