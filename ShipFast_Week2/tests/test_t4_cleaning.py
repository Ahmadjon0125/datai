"""Tests for T4: clean_shipments."""
from decimal import Decimal

import pandas as pd

from shipfast.cleaning import clean_shipments

CARRIERS = [{"code": "SWF", "name": "Swift Cargo"}, {"code": "ORZ", "name": "Orzu Express"}]
CITIES = {"Tashkent": ["toshkent", "ташкент"], "Bukhara": ["buxoro", "буxаро"]}


def _row(**overrides):
    base = {
        "shipment_id": "SF-1", "customer_phone": "+998901234567", "carrier_code": "SWF",
        "origin_city": "Tashkent", "dest_city": "Bukhara", "created_at": "2026-11-01 10:00:00",
        "promised_date": "2026-11-05", "weight_kg": "1.5", "cost": "100 000", "currency": "UZS",
        "status": "delivered", "updated_at": "2026-11-02 10:00:00",
    }
    base.update(overrides)
    return base


def test_dedupe_latest_version_wins():
    raw = pd.DataFrame([
        _row(shipment_id="SF-1", updated_at="2026-11-02 10:00:00", status="created"),
        _row(shipment_id="SF-1", updated_at="2026-11-03 10:00:00", status="delivered"),
    ])
    clean, rejects = clean_shipments(raw, CARRIERS, CITIES)
    assert len(clean) == 1
    assert clean.iloc[0]["status"] == "delivered"
    assert len(rejects) == 0


def test_dedupe_tie_later_row_wins():
    raw = pd.DataFrame([
        _row(shipment_id="SF-1", status="created"),   # same updated_at
        _row(shipment_id="SF-1", status="lost"),     # later row -> wins
    ])
    clean, _ = clean_shipments(raw, CARRIERS, CITIES)
    assert len(clean) == 1
    assert clean.iloc[0]["status"] == "lost"


def test_missing_id_rejected():
    raw = pd.DataFrame([_row(shipment_id="   ")])
    clean, rejects = clean_shipments(raw, CARRIERS, CITIES)
    assert len(clean) == 0
    assert rejects.iloc[0]["reason"] == "MISSING_ID"
    assert rejects.iloc[0]["shipment_id"] == ""
    assert rejects.iloc[0]["row"] == 1


def test_reject_reasons_and_order():
    raw = pd.DataFrame([
        _row(shipment_id="SF-2", created_at=""),                    # BAD_DATE
        _row(shipment_id="SF-3", weight_kg="abc"),                 # BAD_WEIGHT (unparseable)
        _row(shipment_id="SF-4", weight_kg="0"),                    # BAD_WEIGHT (<= 0)
        _row(shipment_id="SF-5", cost=""),                           # BAD_COST
        _row(shipment_id="SF-6", carrier_code="XXX"),               # UNKNOWN_CARRIER
        _row(shipment_id="SF-7", origin_city="Atlantis"),           # UNKNOWN_CITY
        _row(shipment_id="SF-8", status="shipped"),                 # BAD_STATUS
    ])
    clean, rejects = clean_shipments(raw, CARRIERS, CITIES)
    assert len(clean) == 0
    assert list(rejects["reason"]) == ["BAD_DATE", "BAD_WEIGHT", "BAD_WEIGHT", "BAD_COST",
                                       "UNKNOWN_CARRIER", "UNKNOWN_CITY", "BAD_STATUS"]
    assert list(rejects["row"]) == [1, 2, 3, 4, 5, 6, 7]
    assert list(rejects["shipment_id"]) == ["SF-2", "SF-3", "SF-4", "SF-5", "SF-6", "SF-7", "SF-8"]


def test_first_applicable_reason_wins():
    # bad date AND bad weight AND bad cost -> only BAD_DATE reported
    raw = pd.DataFrame([_row(shipment_id="SF-9", created_at="nope", weight_kg="abc", cost="-5")])
    _, rejects = clean_shipments(raw, CARRIERS, CITIES)
    assert len(rejects) == 1
    assert rejects.iloc[0]["reason"] == "BAD_DATE"


def test_normalisation():
    raw = pd.DataFrame([_row(carrier_code=" swf ", origin_city="toshkent", dest_city="  Bukhara ",
                             currency=" uzs ", status=" IN-TRANSIT ", customer_phone="8 90 123-45-67")])
    clean, _ = clean_shipments(raw, CARRIERS, CITIES)
    row = clean.iloc[0]
    assert row["carrier_code"] == "SWF"
    assert row["origin_city"] == "Tashkent"
    assert row["dest_city"] == "Bukhara"
    assert row["currency"] == "UZS"
    assert row["status"] == "in_transit"
    assert row["customer_phone"] == "+998901234567"
    assert row["cost"] == Decimal("100000.00")
    assert row["weight_kg"] == 1.5


def test_canceled_spelling():
    raw = pd.DataFrame([_row(status="Canceled")])
    clean, _ = clean_shipments(raw, CARRIERS, CITIES)
    assert clean.iloc[0]["status"] == "cancelled"


def test_clean_sorted_by_shipment_id():
    raw = pd.DataFrame([_row(shipment_id="SF-3"), _row(shipment_id="SF-1"), _row(shipment_id="SF-2")])
    clean, _ = clean_shipments(raw, CARRIERS, CITIES)
    assert list(clean["shipment_id"]) == ["SF-1", "SF-2", "SF-3"]


def test_empty_promised_date_is_fine():
    raw = pd.DataFrame([_row(promised_date="")])
    clean, rejects = clean_shipments(raw, CARRIERS, CITIES)
    assert len(clean) == 1
    assert clean.iloc[0]["promised_date"] is None
    assert len(rejects) == 0