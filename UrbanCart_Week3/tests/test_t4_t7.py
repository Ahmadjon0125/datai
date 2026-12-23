"""Our own tests for T4-T7. T5-T7 need a database: set URBANCART_TEST_DSN (they WIPE the schema)."""
import datetime as dt
import os
from decimal import Decimal
from pathlib import Path

import pytest

from urbancart import report, transform, warehouse

DAY = dt.date(2026, 12, 5)
OTHER = dt.date(2026, 12, 4)
CATALOG = {"SKU-1": "pcs", "SKU-2": "kg"}
HEADER = "receipt_id,line_no,sold_at,sku,qty,unit_price,discount,payment\n"
OK_TIME = "2026-12-05 10:00:00"


def read(tmp_path, text, name="S01.csv"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return transform.read_sales_file(path, DAY, CATALOG)


# ---------------------------------------------------------------- T4
def test_first_reason_wins_and_line_numbers(tmp_path):
    b = read(tmp_path, HEADER
             + "R1,1,yesterday,XXX,0,0,9,cash\n"
             + "R1,2,2026-12-05 03:59:59,XXX,0,0,9,cash\n"
             + f"R1,3,{OK_TIME},XXX,0,0,9,cash\n"
             + f"R1,4,{OK_TIME},SKU-1,1.5,0,9,cash\n"
             + f"R1,5,{OK_TIME},SKU-1,1,0,9,cash\n"
             + f"R1,6,{OK_TIME},SKU-1,1,10,9,cash\n"
             + f"R1,7,{OK_TIME}, sku - 1 ,1,10,,cash\n")
    assert b.rejects == [(2, "BAD_TIMESTAMP"), (3, "WRONG_DATE"), (4, "UNKNOWN_SKU"), (5, "BAD_QTY"),
                         (6, "BAD_PRICE"), (7, "BAD_DISCOUNT")]
    assert b.rows_read == 7
    assert [(r["sku"], r["payment"], r["line_no"]) for r in b.rows] == [("SKU-1", "CASH", 7)]


def test_duplicates_only_among_valid_rows(tmp_path):
    b = read(tmp_path, HEADER
             + f"R1,1,{OK_TIME},SKU-1,0,10,,CASH\n"        # rejected: doesn't count as "first"
             + f"R1,1,{OK_TIME},SKU-1,2,10,,CASH\n"        # kept
             + f"R1,1,{OK_TIME},SKU-1,3,10,,CASH\n"        # duplicate
             + f"R1,1,{OK_TIME},SKU-1,x,10,,CASH\n")       # invalid: a reject, not a duplicate
    assert [r["qty"] for r in b.rows] == [2]
    assert b.duplicates == 1
    assert b.rejects == [(2, "BAD_QTY"), (5, "BAD_QTY")]


def test_eu_file_with_another_column_order(tmp_path):
    b = read(tmp_path, "sold_at;payment;cashier_id;receipt_id;line_no;sku;qty;unit_price;discount\n"
                       "06.12.2026 01:30:00;card;C9;R1;1;SKU-2;0,848;1000,50;0,15\n")
    row = b.rows[0]
    assert row["amount"] == Decimal("721.16")               # 0.848 * 1000.50 * 0.85 = 721.1604
    assert row["payment"] == "CARD"


def test_amount_rounds_half_up_also_for_refunds(tmp_path):
    b = read(tmp_path, HEADER + f"R1,1,{OK_TIME},SKU-2,0.5,0.25,,CASH\n"
                              + f"R1R,1,{OK_TIME},SKU-2,-0.5,0.25,,CASH\n")
    assert [r["amount"] for r in b.rows] == [Decimal("0.13"), Decimal("-0.13")]


def test_header_only_file(tmp_path):
    b = read(tmp_path, HEADER)
    assert (b.rows, b.rejects, b.rows_read, b.duplicates) == ([], [], 0, 0)


# ---------------------------------------------------------------- T5-T7
DSN = os.environ.get("URBANCART_TEST_DSN")
needs_db = pytest.mark.skipif(not DSN, reason="set URBANCART_TEST_DSN to run the database tests")


@pytest.fixture
def conn():
    import psycopg2
    connection = psycopg2.connect(DSN)
    with connection.cursor() as cur:
        cur.execute("DROP SCHEMA IF EXISTS urbancart CASCADE")
    connection.commit()
    warehouse.create_tables(connection)
    yield connection
    connection.close()


def make_batch(*lines, rejects=(), name="S01.csv"):
    """lines: (receipt_id, line_no, qty, amount)"""
    rows = [{"receipt_id": r, "line_no": n, "sold_at": dt.datetime(2026, 12, 5, 5, tzinfo=dt.timezone.utc),
             "sku": "SKU-1", "qty": Decimal(q), "unit_price": Decimal(1), "discount": Decimal(0),
             "amount": Decimal(a), "payment": "CASH"} for r, n, q, a in lines]
    return transform.Batch(name, rows, list(rejects), len(rows) + len(rejects), 0)


def table(conn, name, columns="*"):
    with conn.cursor() as cur:
        cur.execute(f"SELECT {columns} FROM urbancart.{name} ORDER BY 1, 2, 3")
        return cur.fetchall()


@needs_db
def test_rerun_replaces_the_day_and_keeps_other_days(conn):
    warehouse.load_sales(conn, OTHER, {"S01": make_batch(("OLD", 1, "1", "10"))})
    warehouse.load_sales(conn, DAY, {"S01": make_batch(("A", 1, "1", "10"), rejects=[(3, "BAD_QTY")]),
                                     "S02": make_batch(("B", 1, "1", "10"))})
    warehouse.load_sales(conn, DAY, {"S01": make_batch(("C", 1, "1", "10"), name="S01_v2.csv")})
    assert table(conn, "sales_lines", "business_date, store_id, receipt_id") == [
        (OTHER, "S01", "OLD"), (DAY, "S01", "C")]
    assert table(conn, "rejects") == []
    assert table(conn, "load_audit", "business_date, store_id, file_name") == [
        (OTHER, "S01", "S01.csv"), (DAY, "S01", "S01_v2.csv")]


@needs_db
def test_error_keeps_the_previous_state(conn):
    warehouse.load_sales(conn, DAY, {"S01": make_batch(("A", 1, "1", "10"))})
    broken = make_batch(("B", 1, "1", "10"), ("B", 1, "1", "10"))       # same primary key twice
    with pytest.raises(Exception):
        warehouse.load_sales(conn, DAY, {"S01": broken})
    assert table(conn, "sales_lines", "business_date, store_id, receipt_id") == [(DAY, "S01", "A")]


@needs_db
def test_mart_and_report(conn):
    warehouse.load_sales(conn, DAY, {
        "S01": make_batch(("A", 1, "2", "20"), ("A", 2, "1", "5.50"), ("AR", 1, "-1", "-10"),
                          rejects=[(9, "WRONG_DATE"), (5, "BAD_QTY"), (6, "BAD_QTY")]),
        "S02": make_batch()})
    for _ in range(2):
        warehouse.build_daily_summary(conn, DAY)
    assert table(conn, "daily_store_sales") == [
        (DAY, "S01", 1, 3, Decimal("25.50"), 10, Decimal("15.50")), (DAY, "S02", 0, 0, 0, 0, 0)]
    found = {"S01": Path("S01.csv"), "S02": Path("S02.csv"), "S13": Path("S13_v2.csv")}
    assert report.build_report(conn, DAY, ["S01", "S02", "S04"], found) == {
        "business_date": "2026-12-05", "expected_stores": ["S01", "S02", "S04"],
        "loaded_stores": ["S01", "S02"], "missing_stores": ["S04"], "ignored_files": ["S13_v2.csv"],
        "rows_loaded": 3, "rows_rejected": 3, "duplicates": 0,
        "rejects_by_reason": {"BAD_QTY": 2, "WRONG_DATE": 1}, "net_amount": "15.50"}


@needs_db
def test_quality_gate(conn):
    assert warehouse.check_quality(conn, DAY, 0.05) == ["NO_DATA"]
    good = [("A", n, "1", "1") for n in range(1, 20)]
    warehouse.load_sales(conn, DAY, {
        "S03": make_batch(("A", 1, "1", "1"), rejects=[(3, "BAD_QTY")]),
        "S01": make_batch(rejects=[(2, "BAD_QTY")]),
        "S02": make_batch(*good, rejects=[(21, "BAD_QTY")]),            # exactly 5%: still fine
        "S04": make_batch()})
    assert warehouse.check_quality(conn, DAY, 0.05) == ["HIGH_REJECTS:S01", "HIGH_REJECTS:S03"]
