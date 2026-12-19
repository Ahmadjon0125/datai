"""T4: shipment cleaning."""
from __future__ import annotations

import datetime as dt
import json
import pathlib

import pandas as pd

from .parsing import normalize_phone, parse_amount, parse_date, parse_datetime, parse_weight  # noqa: F401

CLEAN_COLUMNS = ["shipment_id", "customer_phone", "carrier_code", "origin_city", "dest_city", "created_at",
                 "promised_date", "weight_kg", "cost", "currency", "status", "updated_at"]

VALID_STATUSES = {"created", "in_transit", "delivered", "cancelled", "lost"}


def load_reference(data_dir) -> tuple[list[dict], dict]:
    """Given: returns (carriers, cities) from carriers.json and cities.json."""
    d = pathlib.Path(data_dir)
    carriers = json.loads((d / "carriers.json").read_text(encoding="utf-8"))["carriers"]
    cities = json.loads((d / "cities.json").read_text(encoding="utf-8"))
    return carriers, cities


def read_shipments(path) -> pd.DataFrame:
    """Given: every column as a string, empty cells as "" (not NaN)."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")


def _normalise_status(value) -> str:
    """Trim, lower-case, '-' and spaces -> '_', and 'canceled' spelled 'cancelled'."""
    s = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if s == "canceled":
        s = "cancelled"
    return s


def clean_shipments(raw: pd.DataFrame, carriers: list[dict], cities: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """T4. Returns (clean, rejects). See TASKS.md for the exact rules, columns and order."""
    carrier_codes = {str(c["code"]).strip().upper() for c in carriers}
    city_map: dict[str, str] = {}
    for canonical, aliases in cities.items():
        city_map[str(canonical).strip().casefold()] = canonical
        for alias in aliases:
            city_map[str(alias).strip().casefold()] = canonical

    # Step 1 + 2: reject missing ids; keep only the latest version of each shipment.
    rejects: list[dict] = []
    best: dict[str, tuple] = {}  # shipment_id -> (updated_at, row_index, row)
    for idx, row in enumerate(raw.itertuples(index=False), start=1):
        sid = str(row.shipment_id or "").strip()
        if not sid:
            rejects.append({"row": idx, "shipment_id": "", "reason": "MISSING_ID"})
            continue
        try:
            updated = parse_datetime(row.updated_at)
        except ValueError:
            updated = dt.datetime.min  # spec says updated_at is always valid; be defensive
        current = best.get(sid)
        if current is None or (updated, idx) > (current[0], current[1]):
            best[sid] = (updated, idx, row)

    # Step 3: validate the kept rows; the first applicable reason wins.
    clean_rows: list[dict] = []
    for updated, idx, row in best.values():
        sid = str(row.shipment_id).strip()

        try:
            created = parse_datetime(row.created_at)
        except ValueError:
            created = None
        if created is None:
            rejects.append({"row": idx, "shipment_id": sid, "reason": "BAD_DATE"})
            continue
        try:
            promised = parse_date(row.promised_date)
        except ValueError:
            rejects.append({"row": idx, "shipment_id": sid, "reason": "BAD_DATE"})
            continue

        try:
            weight = parse_weight(row.weight_kg)
        except ValueError:
            weight = None
        if weight is None or weight <= 0:
            rejects.append({"row": idx, "shipment_id": sid, "reason": "BAD_WEIGHT"})
            continue

        try:
            cost = parse_amount(row.cost)
        except ValueError:
            cost = None
        if cost is None or cost <= 0:
            rejects.append({"row": idx, "shipment_id": sid, "reason": "BAD_COST"})
            continue

        carrier = str(row.carrier_code or "").strip().upper()
        if carrier not in carrier_codes:
            rejects.append({"row": idx, "shipment_id": sid, "reason": "UNKNOWN_CARRIER"})
            continue

        origin = city_map.get(str(row.origin_city or "").strip().casefold())
        dest = city_map.get(str(row.dest_city or "").strip().casefold())
        if origin is None or dest is None:
            rejects.append({"row": idx, "shipment_id": sid, "reason": "UNKNOWN_CITY"})
            continue

        status = _normalise_status(row.status)
        if status not in VALID_STATUSES:
            rejects.append({"row": idx, "shipment_id": sid, "reason": "BAD_STATUS"})
            continue

        clean_rows.append({
            "shipment_id": sid,
            "customer_phone": normalize_phone(row.customer_phone),
            "carrier_code": carrier,
            "origin_city": origin,
            "dest_city": dest,
            "created_at": created,
            "promised_date": promised,
            "weight_kg": weight,
            "cost": cost,
            "currency": str(row.currency or "").strip().upper(),
            "status": status,
            "updated_at": updated,
        })

    clean = pd.DataFrame(clean_rows, columns=CLEAN_COLUMNS)
    if len(clean):
        clean = clean.sort_values("shipment_id").reset_index(drop=True)
    rejects_df = pd.DataFrame(rejects, columns=["row", "shipment_id", "reason"])
    if len(rejects_df):
        rejects_df = rejects_df.sort_values("row").reset_index(drop=True)
    return clean, rejects_df