"""Edge cases that the public examples don't cover (DATASET.md §5, TASKS.md T8)."""
import datetime as dt
from decimal import Decimal

import pandas as pd
import pytest

from shipfast.cleaning import clean_shipments
from shipfast.events import delivery_metrics, read_events
from shipfast.parsing import normalize_phone, parse_amount, parse_date, parse_datetime
from shipfast.report import carrier_report


# --- parse_datetime: a zone does not make other formats valid -------------------------------

@pytest.mark.parametrize("value", [
    "2026-11-11Z",            # a date without a time is not a datetime
    "2026-11-11+05:00",
    "2026-11-11T04Z",         # hour only
    "20261111T041656Z",       # compact ISO form is not an allowed format
    "2026-11-11T04:16:56+05:99",
])
def test_datetime_with_zone_still_needs_an_allowed_format(value):
    with pytest.raises(ValueError):
        parse_datetime(value)


@pytest.mark.parametrize("value, expected", [
    ("2026-11-11T04:16:56Z", dt.datetime(2026, 11, 11, 9, 16, 56)),
    ("2026-11-11T04:16:56+05:00", dt.datetime(2026, 11, 11, 4, 16, 56)),
    ("2026-11-11T04:16:56+03:00", dt.datetime(2026, 11, 11, 6, 16, 56)),
    ("2026-11-11 04:16+0300", dt.datetime(2026, 11, 11, 6, 16)),
    ("2026-11-11T04:16:56-02:00", dt.datetime(2026, 11, 11, 11, 16, 56)),
])
def test_datetime_with_zone_is_converted_to_tashkent(value, expected):
    assert parse_datetime(value) == expected


# --- parse_amount ----------------------------------------------------------------------------

@pytest.mark.parametrize("value", ["1,250.", "12.", "²5", "١٢٣"])
def test_amount_invalid(value):
    with pytest.raises(ValueError):
        parse_amount(value)


@pytest.mark.parametrize("value", [Decimal("NaN"), Decimal("Infinity")])
def test_amount_non_finite_decimal(value):
    with pytest.raises(ValueError):
        parse_amount(value)


def test_amount_both_separators_still_work():
    assert parse_amount("1,250.50") == Decimal("1250.50")
    assert parse_amount("1.250,5") == Decimal("1250.50")


# --- carrier_report: NaN is "no value", not "on time" ----------------------------------------

def test_report_nan_on_time_is_ignored():
    created = dt.datetime(2026, 11, 2, 10, 0)
    clean = pd.DataFrame([
        {"shipment_id": "A", "carrier_code": "X", "status": "delivered", "cost": Decimal("10.00"),
         "currency": "USD", "created_at": created},
        {"shipment_id": "B", "carrier_code": "X", "status": "delivered", "cost": Decimal("10.00"),
         "currency": "USD", "created_at": created},
    ])
    # B has no metrics row -> after the merge its on_time is NaN.
    metrics = pd.DataFrame([{"shipment_id": "A", "delivered_at": None, "transit_hours": None,
                             "on_time": False}])
    report = carrier_report(clean, metrics, [{"code": "X", "name": "X Co"}], lambda d, c: 1.0)
    assert report.loc[0, "on_time_rate"] == 0.0


# --- read_events: strange lines are bad lines, never a crash ---------------------------------

def test_events_strange_lines(tmp_path):
    good = '{"event_id": "E1", "shipment_id": "S1", "type": "delivered", "ts": "2026-11-11T04:00:00Z"}'
    lines = [
        good,
        '{"event_id": ["E2"], "shipment_id": "S1", "type": "delivered", "ts": "2026-11-11T04:00:00Z"}',
        '{"event_id": "E3", "shipment_id": {}, "type": "delivered", "ts": "2026-11-11T04:00:00Z"}',
        '{"event_id": "E4", "shipment_id": "S1", "type": "deliv',   # truncated
    ]
    data = ("﻿" + "\r\n".join(lines) + "\r\n").encode("utf-8") + b'{"event_id": "E5\xe2\x82'
    (tmp_path / "2026-11-11.jsonl").write_bytes(data)
    events, stats = read_events(tmp_path)
    assert list(events["event_id"]) == ["E1"]
    assert stats == {"files": 1, "lines": 5, "bad_lines": 4, "duplicates": 0, "events": 1}


# --- delivery_metrics: NaT promised_date means "unknown" ----------------------------------------

def test_metrics_nat_promised_date():
    clean = pd.DataFrame([{"shipment_id": "S1", "status": "delivered",
                           "created_at": dt.datetime(2026, 11, 1, 10), "promised_date": pd.NaT}])
    events = pd.DataFrame([{"event_id": "E1", "shipment_id": "S1", "type": "delivered",
                            "ts": dt.datetime(2026, 11, 2, 10)}])
    m = delivery_metrics(clean, events)
    assert m.loc[0, "transit_hours"] == 24.0
    assert m.loc[0, "on_time"] is None


# --- small input types -------------------------------------------------------------------------

def test_phone_only_ascii_digits():
    assert normalize_phone("90 123 45 6²") is None  # 8 real digits + "²"
    assert normalize_phone("8 90 123-45-67") == "+998901234567"


def test_parse_date_accepts_date_objects():
    assert parse_date(dt.date(2026, 11, 5)) == dt.date(2026, 11, 5)
    assert parse_date(dt.datetime(2026, 11, 5, 13, 0)) == dt.date(2026, 11, 5)


# --- empty inputs never crash -----------------------------------------------------------------

def test_empty_inputs(tmp_path):
    raw = pd.DataFrame(columns=["shipment_id", "customer_phone", "carrier_code", "origin_city",
                                "dest_city", "created_at", "promised_date", "weight_kg", "cost",
                                "currency", "status", "updated_at"])
    clean, rejects = clean_shipments(raw, [{"code": "X", "name": "X Co"}], {"Tashkent": []})
    assert len(clean) == 0 and len(rejects) == 0
    events, stats = read_events(tmp_path)
    assert len(events) == 0 and stats["files"] == 0
    metrics = delivery_metrics(clean, events)
    assert len(metrics) == 0
    report = carrier_report(clean, metrics, [{"code": "X", "name": "X Co"}], lambda d, c: 1.0)
    assert report.to_dict("records") == [{"carrier_code": "X", "carrier_name": "X Co", "shipments": 0,
                                          "delivered": 0, "on_time_rate": None,
                                          "avg_transit_hours": None, "revenue_usd": 0.0}]
