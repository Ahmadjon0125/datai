"""T4: read one POS file into valid rows and rejects."""
from __future__ import annotations

import csv
import datetime as dt
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import parsing


@dataclass
class Batch:
    """The result of reading one POS file (given: don't change it)."""
    file_name: str
    rows: list[dict] = field(default_factory=list)       # valid, de-duplicated lines
    rejects: list[tuple[int, str]] = field(default_factory=list)   # (line_number, reason)
    rows_read: int = 0
    duplicates: int = 0


def load_catalog(landing_dir) -> dict[str, str]:
    """sku -> unit ('pcs' or 'kg'). Given."""
    with open(Path(landing_dir) / "catalog" / "products.csv", newline="", encoding="utf-8") as f:
        return {r["sku"].strip().upper(): r["unit"].strip() for r in csv.DictReader(f)}


def _check_row(row: dict, business_date: dt.date, catalog: dict[str, str]) -> tuple[dict, str]:
    """Check one data row in the order of DATASET.md. Returns (clean row, "") or ({}, reason)."""
    try:
        sold_at = parsing.parse_sold_at(row["sold_at"] or "")
        row_date = parsing.business_date_of(sold_at)
    except (ValueError, OverflowError):         # OverflowError: a date like 0001-01-01 00:00:00
        return {}, "BAD_TIMESTAMP"
    if row_date != business_date:
        return {}, "WRONG_DATE"

    sku = "".join((row["sku"] or "").split()).upper()       # split() removes every kind of space
    if sku not in catalog:
        return {}, "UNKNOWN_SKU"

    try:
        qty = parsing.parse_qty(row["qty"] or "", catalog[sku])
    except ValueError:
        return {}, "BAD_QTY"
    try:
        unit_price = parsing.parse_price(row["unit_price"] or "")
    except ValueError:
        return {}, "BAD_PRICE"
    try:
        discount = parsing.parse_discount(row["discount"] or "")
    except ValueError:
        return {}, "BAD_DISCOUNT"

    amount = (qty * unit_price * (1 - discount)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return {
        "receipt_id": row["receipt_id"],
        "line_no": int(row["line_no"]),
        "sold_at": sold_at,
        "sku": sku,
        "qty": qty,
        "unit_price": unit_price,
        "discount": discount,
        "amount": amount,
        "payment": (row["payment"] or "").upper(),
    }, ""


def read_sales_file(path, business_date: dt.date, catalog: dict[str, str]) -> Batch:
    """T4. Read one POS file: valid de-duplicated rows, rejects with line numbers (DATASET.md §2)."""
    path = Path(path)
    batch = Batch(file_name=path.name)
    seen: set[tuple[str, int]] = set()          # (receipt_id, line_no) of the valid rows

    # utf-8-sig is UTF-8 that also accepts an invisible BOM mark at the start of the file
    with open(path, newline="", encoding="utf-8-sig") as f:
        delimiter = ";" if ";" in f.readline() else ","
        f.seek(0)
        reader = csv.DictReader(f, delimiter=delimiter)
        for raw in reader:
            batch.rows_read += 1
            row, reason = _check_row(raw, business_date, catalog)
            if reason:
                batch.rejects.append((reader.line_num, reason))
                continue
            key = (row["receipt_id"], row["line_no"])
            if key in seen:
                batch.duplicates += 1
                continue
            seen.add(key)
            batch.rows.append(row)
    return batch
