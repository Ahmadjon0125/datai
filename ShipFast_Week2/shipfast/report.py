"""T8: carrier report."""
from __future__ import annotations

import pandas as pd

REPORT_COLUMNS = ["carrier_code", "carrier_name", "shipments", "delivered", "on_time_rate",
                  "avg_transit_hours", "revenue_usd"]


def _keep_none(df: pd.DataFrame, cols) -> pd.DataFrame:
    """Keep None as None (pandas would coerce float columns to NaN)."""
    for c in cols:
        df[c] = df[c].astype(object).where(df[c].notna(), None)
    return df


def carrier_report(clean: pd.DataFrame, metrics: pd.DataFrame, carriers: list[dict], get_rate) -> pd.DataFrame:
    """T8. One row per carrier in carriers.json, sorted by carrier_code. get_rate(date, currency) -> float."""
    joined = clean.merge(metrics[["shipment_id", "delivered_at", "transit_hours", "on_time"]],
                         on="shipment_id", how="left")
    active = joined[joined["status"] != "cancelled"]  # cancelled shipments are excluded from every column
    rows: list[dict] = []
    for carrier in carriers:
        code = carrier["code"]
        sub = active[active["carrier_code"] == str(code).strip().upper()]
        shipments = len(sub)
        delivered_mask = sub["delivered_at"].notna()
        delivered = int(delivered_mask.sum())
        # pd.notna treats None, NaN and pd.NA all as "missing" (a NaN must not count as on time).
        on_times = [bool(v) for v in sub["on_time"] if pd.notna(v)]
        on_time_rate = round(sum(on_times) / len(on_times), 4) if on_times else None
        transits = [float(v) for v in sub.loc[delivered_mask, "transit_hours"] if pd.notna(v)]
        avg_transit_hours = round(sum(transits) / len(transits), 2) if transits else None
        revenue_usd = 0.0
        if shipments:
            total = 0.0
            for r in sub.itertuples(index=False):
                total += float(r.cost) / float(get_rate(r.created_at.date(), r.currency))
            revenue_usd = round(total, 2)
        rows.append({"carrier_code": code, "carrier_name": carrier["name"], "shipments": shipments,
                     "delivered": delivered, "on_time_rate": on_time_rate,
                     "avg_transit_hours": avg_transit_hours, "revenue_usd": revenue_usd})
    report = pd.DataFrame(rows, columns=REPORT_COLUMNS)
    if len(report):
        report = report.sort_values("carrier_code").reset_index(drop=True)
    return _keep_none(report, ["on_time_rate", "avg_transit_hours"])