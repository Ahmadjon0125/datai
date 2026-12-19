"""Tests for T8: carrier_report."""
import datetime as dt
from decimal import Decimal

import pandas as pd

from shipfast.report import REPORT_COLUMNS, carrier_report

CARRIERS = [{"code": "SWF", "name": "Swift Cargo"}, {"code": "ORZ", "name": "Orzu Express"},
            {"code": "ZZZ", "name": "No Shipments Inc"}]


def _clean():
    return pd.DataFrame([
        {"shipment_id": "SF-1", "carrier_code": "SWF", "status": "delivered", "currency": "USD",
         "created_at": dt.datetime(2026, 11, 1, 10, 0), "cost": Decimal("100.00")},
        {"shipment_id": "SF-2", "carrier_code": "SWF", "status": "cancelled", "currency": "USD",
         "created_at": dt.datetime(2026, 11, 1, 10, 0), "cost": Decimal("50.00")},
        {"shipment_id": "SF-3", "carrier_code": "SWF", "status": "delivered", "currency": "USD",
         "created_at": dt.datetime(2026, 11, 2, 10, 0), "cost": Decimal("50.00")},
    ])


def _metrics():
    return pd.DataFrame([
        {"shipment_id": "SF-1", "delivered_at": dt.datetime(2026, 11, 2, 10, 0), "transit_hours": 24.0,
         "on_time": True},
        {"shipment_id": "SF-2", "delivered_at": None, "transit_hours": None, "on_time": None},
        {"shipment_id": "SF-3", "delivered_at": None, "transit_hours": None, "on_time": None},
    ])


def test_carrier_report():
    rep = carrier_report(_clean(), _metrics(), CARRIERS, lambda day, currency: 1.0)
    assert list(rep.columns) == REPORT_COLUMNS
    assert list(rep["carrier_code"]) == ["ORZ", "SWF", "ZZZ"]  # sorted by carrier_code
    swf = rep[rep["carrier_code"] == "SWF"].iloc[0]
    assert swf["shipments"] == 2          # cancelled excluded
    assert swf["delivered"] == 1
    assert swf["on_time_rate"] == 1.0     # 1 of 1 known
    assert swf["avg_transit_hours"] == 24.0
    assert swf["revenue_usd"] == 150.0    # 100 + 50, cancelled excluded
    zzz = rep[rep["carrier_code"] == "ZZZ"].iloc[0]
    assert zzz["shipments"] == 0
    assert zzz["delivered"] == 0
    assert zzz["on_time_rate"] is None
    assert zzz["avg_transit_hours"] is None
    assert zzz["revenue_usd"] == 0.0


def test_on_time_rate_denominator():
    clean = pd.DataFrame([
        {"shipment_id": "SF-1", "carrier_code": "SWF", "status": "delivered", "currency": "USD",
         "created_at": dt.datetime(2026, 11, 1, 10, 0), "cost": Decimal("10.00")},
        {"shipment_id": "SF-2", "carrier_code": "SWF", "status": "in_transit", "currency": "USD",
         "created_at": dt.datetime(2026, 11, 1, 10, 0), "cost": Decimal("10.00")},
    ])
    metrics = pd.DataFrame([
        {"shipment_id": "SF-1", "delivered_at": dt.datetime(2026, 11, 2, 10, 0), "transit_hours": 24.0,
         "on_time": True},
        {"shipment_id": "SF-2", "delivered_at": None, "transit_hours": None, "on_time": None},
    ])
    rep = carrier_report(clean, metrics, [{"code": "SWF", "name": "Swift"}], lambda d, c: 1.0)
    row = rep.iloc[0]
    # only SF-1 has a known on_time -> rate = 1/1 = 1.0; SF-2 (None) excluded from denominator
    assert row["on_time_rate"] == 1.0
    assert row["shipments"] == 2