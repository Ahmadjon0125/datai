"""Tests for T9: load_shipments (requires a PostgreSQL DSN; set SHIPFAST_DSN to run)."""
import datetime as dt
import os
from decimal import Decimal

import pandas as pd
import pytest

from shipfast.load import load_shipments

DSN = os.environ.get("SHIPFAST_DSN", "")

pytestmark = pytest.mark.skipif(not DSN, reason="set SHIPFAST_DSN (e.g. postgresql://postgres:postgres@localhost:5432/postgres) to run")


def _clean():
    return pd.DataFrame([{
        "shipment_id": "SF-1", "customer_phone": "+998901234567", "carrier_code": "SWF",
        "origin_city": "Tashkent", "dest_city": "Bukhara", "created_at": dt.datetime(2026, 11, 1, 10, 0),
        "promised_date": dt.date(2026, 11, 5), "weight_kg": 1.5, "cost": Decimal("100.00"),
        "currency": "UZS", "status": "delivered", "updated_at": dt.datetime(2026, 11, 2, 10, 0),
    }])


def test_load_is_idempotent():
    import psycopg

    load_shipments(_clean(), DSN)
    load_shipments(_clean(), DSN)  # second run must not duplicate or error
    with psycopg.connect(DSN) as conn:
        rows = conn.execute("SELECT count(*), max(updated_at) FROM shipfast.shipments").fetchone()
    assert rows[0] == 1