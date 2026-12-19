"""Tests for T5–T6: read_events and delivery_metrics."""
import datetime as dt

import pandas as pd

from shipfast.events import delivery_metrics, read_events


def _write(path, *lines):
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_read_events(tmp_path):
    _write(tmp_path / "2026-11-01.jsonl",
           '{"event_id": "E1", "shipment_id": "SF-1", "type": "delivered", "ts": "2026-11-01T10:00:00+05:00"}',
           '',                                        # blank: skipped, not counted
           'not json',                                # bad: invalid JSON
           '{"event_id": "E2", "shipment_id": "SF-1", "type": "delivered"}',   # bad: missing ts
           '{"event_id": "E1", "shipment_id": "SF-2", "type": "picked_up", "ts": "2026-11-01T09:00:00+05:00"}',  # dup
           '[1, 2]')                                 # bad: not an object
    _write(tmp_path / "2026-11-02.jsonl",
           '{"event_id": "E3", "shipment_id": "SF-3", "type": "in_transit", "ts": "2026-11-02T08:00:00Z"}',
           '{"event_id": "", "shipment_id": "SF-3", "type": "in_transit", "ts": "2026-11-02T08:00:00Z"}')  # empty field
    (tmp_path / "notes.txt").write_text("ignored\n", encoding="utf-8")  # not .jsonl: ignored

    events, stats = read_events(tmp_path)
    assert stats == {"files": 2, "lines": 7, "bad_lines": 4, "duplicates": 1, "events": 2}
    assert list(events["event_id"]) == ["E1", "E3"]     # sorted by ts, then event_id
    # ts converted to naive Tashkent time: 08:00Z -> 13:00
    assert events.iloc[1]["ts"] == dt.datetime(2026, 11, 2, 13, 0)


def test_read_events_empty_folder(tmp_path):
    events, stats = read_events(tmp_path)
    assert stats == {"files": 0, "lines": 0, "bad_lines": 0, "duplicates": 0, "events": 0}
    assert list(events.columns) == ["event_id", "shipment_id", "type", "ts"]


def _clean():
    return pd.DataFrame([
        {"shipment_id": "SF-1", "created_at": dt.datetime(2026, 11, 1, 10, 0),
         "promised_date": dt.date(2026, 11, 5), "status": "delivered"},
        {"shipment_id": "SF-2", "created_at": dt.datetime(2026, 11, 1, 10, 0),
         "promised_date": dt.date(2026, 11, 5), "status": "cancelled"},
        {"shipment_id": "SF-3", "created_at": dt.datetime(2026, 11, 1, 10, 0),
         "promised_date": None, "status": "in_transit"},
        {"shipment_id": "SF-4", "created_at": dt.datetime(2026, 11, 1, 10, 0),
         "promised_date": dt.date(2026, 11, 2), "status": "in_transit"},
    ])


def _events():
    return pd.DataFrame([
        {"event_id": "E1", "shipment_id": "SF-1", "type": "delivered", "ts": dt.datetime(2026, 11, 3, 12, 0)},
        {"event_id": "E2", "shipment_id": "SF-1", "type": "delivered", "ts": dt.datetime(2026, 11, 2, 12, 0)},
        {"event_id": "E3", "shipment_id": "SF-1", "type": "delivered", "ts": dt.datetime(2026, 11, 1, 9, 0)},
        {"event_id": "E4", "shipment_id": "SF-2", "type": "delivered", "ts": dt.datetime(2026, 11, 3, 12, 0)},
        {"event_id": "E5", "shipment_id": "SF-3", "type": "delivered", "ts": dt.datetime(2026, 11, 4, 10, 0)},
        {"event_id": "E6", "shipment_id": "SF-4", "type": "delivered", "ts": dt.datetime(2026, 11, 3, 10, 0)},
    ])


def test_delivery_metrics():
    m = delivery_metrics(_clean(), _events())
    row = {r.shipment_id: r for r in m.itertuples(index=False)}
    # SF-1: earliest delivered after creation (Nov 2 12:00); Nov 1 09:00 ignored (before creation).
    assert row["SF-1"].delivered_at == dt.datetime(2026, 11, 2, 12, 0)
    assert row["SF-1"].transit_hours == 26.0
    assert row["SF-1"].on_time == True
    # SF-2: cancelled -> never delivered.
    assert row["SF-2"].delivered_at is None
    assert row["SF-2"].transit_hours is None
    assert row["SF-2"].on_time is None
    # SF-3: in_transit status but a delivered event -> delivered; no promised date -> on_time None.
    assert row["SF-3"].delivered_at == dt.datetime(2026, 11, 4, 10, 0)
    assert row["SF-3"].on_time is None
    # SF-4: delivered Nov 3 > promised Nov 2 -> late.
    assert row["SF-4"].on_time == False
    assert list(m["shipment_id"]) == ["SF-1", "SF-2", "SF-3", "SF-4"]