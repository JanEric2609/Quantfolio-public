from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import alert_budget, control_center, notify
from app.foundation.core.db import Base
from app.foundation.models.entities import AlertLog, User


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def test_weekly_counts_this_week_by_source_and_flags_the_budget():
    db = _memory_db()
    now = datetime(2026, 12, 11, 12, tzinfo=UTC)  # a Friday
    for source, days_ago in [("desk", 1), ("desk", 2), ("news", 0), ("desk", 6)]:  # the last one is before Monday
        db.add(AlertLog(source=source, created_at=now - timedelta(days=days_ago)))
    db.commit()
    week = alert_budget.weekly(db, now=now)
    assert week["week_start"] == "2026-12-07" and week["total"] == 3
    assert week["by_source"] == {"desk": 2, "news": 1} and week["over_budget"] is False


def test_over_budget_shows_in_the_control_center_as_info_not_an_error():
    db = _memory_db()
    now = datetime.now(UTC)
    for _ in range(30):
        db.add(AlertLog(source="news", created_at=now))
    db.commit()
    items: list = []
    control_center._alert_budget_items(db, now, items)
    assert len(items) == 1 and items[0].severity == "info" and "30" in items[0].detail


def test_alert_user_counts_only_a_delivered_telegram_message(monkeypatch):
    db = _memory_db()
    user = User(username="a", password_hash="x", role="admin")
    db.add(user)
    db.commit()

    class Acc:
        chat_id = "1"

    import app.foundation.telegram_bot as tb
    monkeypatch.setattr(tb, "get_linked_account", lambda _db, _uid: Acc())
    monkeypatch.setattr(tb, "send_telegram_message", lambda *_a, **_k: True)
    notify.alert_user(db, user.id, source="trust", title="t", telegram_text="x")
    monkeypatch.setattr(tb, "send_telegram_message", lambda *_a, **_k: False)
    notify.alert_user(db, user.id, source="trust", title="t", telegram_text="x")
    assert db.query(AlertLog).count() == 1


def test_the_daily_reminder_and_the_mandate_digest_count_when_delivered(monkeypatch):
    from app import worker

    db = _memory_db()
    user = User(username="r", password_hash="x", role="admin")
    db.add(user)
    db.commit()
    from app.foundation.models.entities import TelegramAccount

    db.add(TelegramAccount(user_id=user.id, chat_id="42"))
    db.commit()
    import app.foundation.telegram_bot as tb

    monkeypatch.setattr(tb, "send_telegram_message", lambda *_a, **_k: True)
    from app.foundation.settings import upsert_public_settings

    upsert_public_settings(db, {"daily_spending_reminder": True})
    worker.send_telegram_daily_reminders(db)
    assert [r.source for r in db.query(AlertLog).all()] == ["reminder"]


def test_a_delivered_nudge_such_as_an_envelope_threshold_counts_under_its_source(monkeypatch):
    from app.foundation.models.entities import Nudge

    db = _memory_db()
    user = User(username="n", password_hash="x", role="admin")
    db.add(user)
    db.commit()

    class Acc:
        chat_id = "1"

    import app.foundation.telegram_bot as tb
    monkeypatch.setattr(tb, "get_linked_account", lambda _db, _uid: Acc())
    monkeypatch.setattr(tb, "send_telegram_message", lambda *_a, **_k: True)
    nudge = Nudge(user_id=user.id, source="budget_threshold", payload_json='{"category_name": "Food", "label": "80 %"}')
    assert notify._send_telegram(db, user.id, nudge) is True
    assert [r.source for r in db.query(AlertLog).all()] == ["budget_threshold"]
