"""T10: the pipeline.

    python -m shipfast.main --data data --out out --api-url http://localhost:8000 --api-key dev-key [--dsn ...]
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import pathlib
import sys
from collections import Counter
from decimal import Decimal

from .api import ApiClient
from .cleaning import CLEAN_COLUMNS, clean_shipments, load_reference, read_shipments
from .events import delivery_metrics, read_events
from .load import load_shipments
from .report import REPORT_COLUMNS, carrier_report


def _is_empty(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def _dt_str(x) -> str:
    return "" if _is_empty(x) else x.strftime("%Y-%m-%d %H:%M:%S")


def _date_str(x) -> str:
    return "" if _is_empty(x) else x.strftime("%Y-%m-%d")


def _num(x, decimals: int) -> str:
    if _is_empty(x):
        return ""
    if isinstance(x, Decimal):
        return f"{x:.{decimals}f}"
    return f"{float(x):.{decimals}f}"


def _bool_str(x) -> str:
    if _is_empty(x):
        return ""
    return "true" if x else "false"


def _write_csv(path, header, rows) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        writer.writerows(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--api-url", required=True)
    ap.add_argument("--api-key", required=True)
    ap.add_argument("--dsn", help="optional: also load the clean shipments into PostgreSQL")
    a = ap.parse_args(argv)

    data_dir = pathlib.Path(a.data)
    out_dir = pathlib.Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Reference data, shipments, cleaning (T4).
    carriers, cities = load_reference(data_dir)
    raw = read_shipments(data_dir / "shipments.csv")
    clean, rejects = clean_shipments(raw, carriers, cities)

    # 2. Events (T5) and delivery metrics (T6).
    events, event_stats = read_events(data_dir / "events")
    metrics = delivery_metrics(clean, events)

    # 3. Carrier report with live rates (T7, T8).
    client = ApiClient(a.api_url, a.api_key)
    report = carrier_report(clean, metrics, carriers, client.get_rate)

    # 4. All customers (T7).
    customers = client.get_all_customers()

    # 5. Optional PostgreSQL load (T9).
    if a.dsn:
        load_shipments(clean, a.dsn)

    # Outputs.
    _write_csv(out_dir / "clean_shipments.csv", CLEAN_COLUMNS,
               [[r.shipment_id,
                 "" if _is_empty(r.customer_phone) else r.customer_phone,
                 r.carrier_code, r.origin_city, r.dest_city,
                 _dt_str(r.created_at), _date_str(r.promised_date),
                 _num(r.weight_kg, 3), _num(r.cost, 2), r.currency, r.status,
                 _dt_str(r.updated_at)] for r in clean.itertuples(index=False)])

    _write_csv(out_dir / "rejects.csv", ["row", "shipment_id", "reason"],
               [[r.row, r.shipment_id, r.reason] for r in rejects.itertuples(index=False)])

    _write_csv(out_dir / "delivery_metrics.csv",
               ["shipment_id", "delivered_at", "transit_hours", "on_time"],
               [[r.shipment_id, _dt_str(r.delivered_at), _num(r.transit_hours, 2), _bool_str(r.on_time)]
                for r in metrics.itertuples(index=False)])

    _write_csv(out_dir / "carrier_report.csv", REPORT_COLUMNS,
               [[r.carrier_code, r.carrier_name, r.shipments, r.delivered,
                 _num(r.on_time_rate, 4), _num(r.avg_transit_hours, 2), _num(r.revenue_usd, 2)]
                for r in report.itertuples(index=False)])

    summary = {
        "rows_read": len(raw),
        "clean": len(clean),
        "rejected": len(rejects),
        "rejects_by_reason": dict(Counter(rejects["reason"])),
        "events": event_stats,
        "customers": len(customers),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())