"""L-D1: the monthly restore test shows up in the attention list when it fails or stops."""
import json
from datetime import UTC, datetime, timedelta

from app.foundation import control_center as cc

NOW = datetime(2027, 3, 1, tzinfo=UTC)


def _items(tmp_path, monkeypatch, payload):
    path = tmp_path / "restore-test.json"
    if payload is not None:
        path.write_text(payload if isinstance(payload, str) else json.dumps(payload))
    monkeypatch.setattr(cc, "RESTORE_TEST_STATUS_FILE", str(path))
    items: list[cc.AttentionItem] = []
    cc._restore_test_items(NOW, items)
    return [(i.id, i.severity) for i in items]


def test_silent_before_the_first_run_and_after_a_good_one(tmp_path, monkeypatch):
    assert _items(tmp_path, monkeypatch, None) == []
    ok = {"status": "ok", "finished_at": (NOW - timedelta(days=28)).isoformat()}
    assert _items(tmp_path, monkeypatch, ok) == []


def test_failed_stale_and_unreadable(tmp_path, monkeypatch):
    failed = {"status": "failed", "finished_at": NOW.isoformat(), "detail": "ERROR: x"}
    assert _items(tmp_path, monkeypatch, failed) == [("restore-test-failed", "error")]
    old = {"status": "ok", "finished_at": (NOW - timedelta(days=45)).isoformat()}
    assert _items(tmp_path, monkeypatch, old) == [("restore-test-stale", "warning")]
    assert _items(tmp_path, monkeypatch, "not json") == [("restore-test-failed", "error")]
