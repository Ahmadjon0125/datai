"""T5–T6: tracking events and delivery metrics."""
from __future__ import annotations

import json
import pathlib

import pandas as pd

from .parsing import parse_datetime

_EVENT_FIELDS = ("event_id", "shipment_id", "type", "ts")


def _keep_none(df: pd.DataFrame, cols) -> pd.DataFrame:
    """Keep None as None (pandas would coerce float columns to NaN)."""
    for c in cols:
        df[c] = df[c].astype(object).where(df[c].notna(), None)
    return df


def read_events(folder) -> tuple[pd.DataFrame, dict]:
    """T5. Read every *.jsonl file in folder -> (events DataFrame, stats dict)."""
    files = sorted(pathlib.Path(folder).glob("*.jsonl"))
    events: list[dict] = []
    seen_ids: set = set()
    lines = bad_lines = duplicates = 0
    for path in files:
        # utf-8-sig drops a BOM; errors="replace" turns broken bytes (e.g. a cut-off line) into
        # replacement characters, so such a line becomes a bad line instead of crashing the read.
        with open(path, encoding="utf-8-sig", errors="replace") as fh:
            file_lines = fh.read().split("\n")
        for line in file_lines:
            if not line.strip():
                continue  # blank lines are skipped and not counted
            lines += 1
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                bad_lines += 1
                continue
            if not isinstance(obj, dict):
                bad_lines += 1
                continue
            values = {}
            incomplete = False
            for field in _EVENT_FIELDS:
                v = obj.get(field)
                # Missing, empty, or not a simple value (a list/dict can't be an id or a time).
                if v is None or isinstance(v, (dict, list, bool)) or (isinstance(v, str) and not v.strip()):
                    incomplete = True
                    break
                values[field] = v
            if incomplete:
                bad_lines += 1
                continue
            try:
                ts = parse_datetime(values["ts"])
            except ValueError:
                bad_lines += 1
                continue
            if ts is None:
                bad_lines += 1
                continue
            event_id = values["event_id"]
            if event_id in seen_ids:
                duplicates += 1
                continue
            seen_ids.add(event_id)
            events.append({"event_id": event_id, "shipment_id": values["shipment_id"],
                           "type": values["type"], "ts": ts})
    df = pd.DataFrame(events, columns=["event_id", "shipment_id", "type", "ts"])
    if len(df):
        df = df.sort_values(["ts", "event_id"]).reset_index(drop=True)
    stats = {"files": len(files), "lines": lines, "bad_lines": bad_lines,
             "duplicates": duplicates, "events": len(df)}
    return df, stats


def delivery_metrics(clean: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """T6. One row per clean shipment: shipment_id, delivered_at, transit_hours, on_time."""
    delivered = events[events["type"] == "delivered"] if len(events) else events
    by_shipment: dict = {}
    for sid, grp in delivered.groupby("shipment_id"):
        by_shipment[sid] = list(grp["ts"])

    rows: list[dict] = []
    for r in clean.itertuples(index=False):
        # Earliest delivered event whose ts is not before creation; broken-clock events ignored.
        candidates = [ts for ts in by_shipment.get(r.shipment_id, ()) if ts >= r.created_at]
        delivered_at = min(candidates) if candidates else None
        if r.status == "cancelled":
            delivered_at = None
        transit_hours = round((delivered_at - r.created_at).total_seconds() / 3600.0, 2) if delivered_at else None
        # pd.notna: a missing promised_date may arrive as None, NaN or NaT.
        if delivered_at is not None and pd.notna(r.promised_date):
            on_time = delivered_at.date() <= r.promised_date
        else:
            on_time = None
        rows.append({"shipment_id": r.shipment_id, "delivered_at": delivered_at,
                     "transit_hours": transit_hours, "on_time": on_time})
    df = pd.DataFrame(rows, columns=["shipment_id", "delivered_at", "transit_hours", "on_time"])
    if len(df):
        df = df.sort_values("shipment_id").reset_index(drop=True)
    return _keep_none(df, ["delivered_at", "transit_hours", "on_time"])