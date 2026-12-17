"""The Sunday brief (I3): its lines, its failure isolation and its send."""
from datetime import UTC, datetime
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.decision import sunday_brief as sb
from app.foundation.core.db import Base
from app.foundation.models.entities import AlertLog, TelegramAccount, User


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


SERIES = [
    {"date": "2026-12-01", "unit_value": 100.0, "benchmark": 100.0, "simple_mix": 100.0},
    {"date": "2026-12-08", "unit_value": 102.0, "benchmark": 101.0, "simple_mix": 100.5},
    {"date": "2026-12-15", "unit_value": 104.04, "benchmark": 100.0, "simple_mix": None},
]


def test_week_change_uses_the_last_point_a_week_back():
    assert round(sb._week_change(SERIES, "unit_value"), 4) == 0.02
    assert round(sb._week_change(SERIES, "benchmark"), 4) == -0.0099
    assert sb._week_change(SERIES[:1], "unit_value") is None
    assert sb._week_change(SERIES[2:] + [], "unit_value") is None
    assert sb._week_change([], "unit_value") is None
    assert sb._week_change(SERIES, "simple_mix") is None  # it does not reach the end day
    assert sb._week_change([{"date": "2026-12-01", "x": 0}, {"date": "2026-12-15", "x": 1}], "x") is None  # zero base


def test_book_line_names_the_comparators_it_has():
    line = sb.book_line({"available": True, "series": SERIES, "benchmark": "EUNL.DE"})
    assert line == "Your book +2.0 % over 7 days, EUNL.DE -1.0 %."
    full = sb.book_line({"available": True, "benchmark": "EUNL.DE", "series": SERIES[:2] + [{**SERIES[2], "simple_mix": 101.0}]})
    assert "simple mix +0.5 %" in full
    assert sb.book_line({"available": False}) is None
    assert sb.book_line({"available": True, "series": SERIES[:1]}) is None
    assert sb.book_line({"available": True, "series": SERIES, "benchmark": None}) is not None


def test_paper_and_dividend_lines():
    books = {"books": [{"excess_pts": 1.0, "word": "Ahead of MSCI World"}, {"excess_pts": -2.0, "word": "Behind MSCI World"},
                       {"excess_pts": None, "word": "Too early"}, {"excess_pts": 0.5, "word": "Too early"}]}
    assert sb.paper_line(books) == "Paper books: 1 of 2 ahead of MSCI World since their start."
    assert sb.paper_line({"books": []}) is None
    assert "about 1 234 EUR from 2 payments" in sb.dividend_line({"upcoming_total_eur": 1234.0, "upcoming": [1, 2], "horizon_days": 30})
    assert sb.dividend_line({"upcoming": [], "upcoming_total_eur": 0.0}) is None


def test_build_drops_a_section_that_fails_and_keeps_the_rest():
    db = _memory_db()
    with patch("app.foundation.book_performance.compute_book_performance", side_effect=RuntimeError("boom")), \
         patch("app.decision.paper_books.books_overview", return_value={"books": [{"excess_pts": 1.0, "word": "x"}]}), \
         patch("app.foundation.dividend_calendar.dividend_calendar", return_value={"upcoming": [], "upcoming_total_eur": 0}):
        text = sb.build(db, "u1")
    assert text.startswith("Your week")
    assert "Your book" not in text and "Paper books: 1 of 1" in text and "Alerts this week: 0 of 25." in text


def _owner(db):
    owner = User(username="o", password_hash="x", role="admin")
    db.add(owner)
    db.commit()
    return owner


def test_send_skips_without_owner_or_chat_and_counts_a_sent_brief():
    db = _memory_db()
    assert sb.send(db) == {"skipped": "no_admin"}
    owner = _owner(db)
    assert sb.send(db) == {"skipped": "no_chat"}
    db.add(TelegramAccount(user_id=owner.id, chat_id="42"))
    db.commit()
    with patch.object(sb, "build", return_value="Your week"), \
         patch("app.foundation.telegram_bot.send_telegram_message", return_value=True) as send:
        assert sb.send(db) == {"sent": True}
    assert send.call_args.args[1:3] == ("42", "Your week")
    assert db.query(AlertLog).filter(AlertLog.source == "sunday_brief").count() == 1
    with patch.object(sb, "build", return_value="x"), patch("app.foundation.telegram_bot.send_telegram_message", return_value=False):
        assert sb.send(db) == {"sent": False}
    assert db.query(AlertLog).filter(AlertLog.source == "sunday_brief").count() == 1


def test_the_desk_digest_hour_calls_the_hook(monkeypatch):
    from app.decision.desk import jobs as desk_jobs

    called = []
    monkeypatch.setattr(desk_jobs, "WEEKLY_BRIEF_HOOK", None)
    desk_jobs.set_weekly_brief_hook(lambda db: called.append(db) or {"sent": True})
    monkeypatch.setattr(desk_jobs, "digest_due", lambda now: True)
    monkeypatch.setattr(desk_jobs, "send_weekly_digest", lambda db, now: {"sent": True})
    monkeypatch.setattr(desk_jobs, "reconcile_external", lambda db: 0)
    monkeypatch.setattr("app.decision.desk.news_digest.digest_due", lambda now: False)
    db = _memory_db()
    monkeypatch.setattr("app.foundation.core.db.SessionLocal", lambda: db)
    scheduler = type("S", (), {"add_job": lambda self, fn, *a, **k: setattr(self, "fn", fn)})()
    monkeypatch.setattr(desk_jobs, "register_cron_job", lambda job_id, fn, **kw: fn)
    out = desk_jobs.register_desk_reconcile_job(scheduler)()
    assert out["brief"] == {"sent": True} and called
    desk_jobs.set_weekly_brief_hook(None)
    monkeypatch.setattr("app.foundation.core.db.SessionLocal", lambda: _memory_db())
    assert "brief" not in desk_jobs.register_desk_reconcile_job(scheduler)()


def test_a_failing_brief_does_not_fail_the_reconcile_job(monkeypatch):
    from app.decision.desk import jobs as desk_jobs

    def boom(_db):
        raise RuntimeError("telegram down")

    monkeypatch.setattr(desk_jobs, "WEEKLY_BRIEF_HOOK", None)
    desk_jobs.set_weekly_brief_hook(boom)
    monkeypatch.setattr(desk_jobs, "digest_due", lambda now: True)
    monkeypatch.setattr(desk_jobs, "send_weekly_digest", lambda db, now: {"sent": True})
    monkeypatch.setattr(desk_jobs, "reconcile_external", lambda db: 0)
    monkeypatch.setattr("app.decision.desk.news_digest.digest_due", lambda now: False)
    monkeypatch.setattr("app.foundation.core.db.SessionLocal", lambda: _memory_db())
    monkeypatch.setattr(desk_jobs, "register_cron_job", lambda job_id, fn, **kw: fn)
    out = desk_jobs.register_desk_reconcile_job(object())()
    assert out["digest"] == {"sent": True} and out["brief"] == {"failed": "RuntimeError"}
