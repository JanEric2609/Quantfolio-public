from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from conftest import _memory_db

from app.decision import paper_books
from app.foundation.models.entities import PaperPortfolio, PaperSnapshot, User


def _book(db, days_old, values, bench):
    user = User(username="b", password_hash="x")
    db.add(user)
    db.commit()
    start = datetime.now(UTC) - timedelta(days=days_old)
    p = PaperPortfolio(user_id=user.id, name="Sleeve", initial_cash=Decimal(1000), baseline_value=Decimal(1000),
                       inception_at=start, mandate="B", managed_by="llm")
    db.add(p)
    db.commit()
    for i, v in enumerate(values):
        db.add(PaperSnapshot(portfolio_id=p.id, date=start.date() + timedelta(days=i), total_value=Decimal(v)))
    db.commit()
    return user, p


def test_a_book_is_indexed_to_100_against_the_benchmark_and_called_too_early_before_30_days(monkeypatch):
    db = _memory_db()
    user, p = _book(db, 10, [1000, 1010, 1020], None)
    start = p.inception_at.date()
    monkeypatch.setattr(paper_books, "passive_benchmark", lambda *_a, **_k: {
        "available": True, "series": {(start + timedelta(days=i)).isoformat(): v for i, v in enumerate([1000, 1005, 1008])}})
    out = paper_books.books_overview(db, user.id)["books"][0]
    assert out["book_index"] == 102.0 and out["benchmark_index"] == 100.8 and out["excess_pts"] == 1.2
    assert out["word"] == "Too early"


def test_after_30_days_the_word_is_ahead_or_behind_never_a_verdict(monkeypatch):
    db = _memory_db()
    values = [1000 + i for i in range(40)]
    user, p = _book(db, 45, values, None)
    start = p.inception_at.date()
    monkeypatch.setattr(paper_books, "passive_benchmark", lambda *_a, **_k: {
        "available": True, "series": {(start + timedelta(days=i)).isoformat(): 1000 + 2 * i for i in range(40)}})
    out = paper_books.books_overview(db, user.id)["books"][0]
    assert out["word"] == "Behind MSCI World" and out["days"] == 39 and len(out["series"]) == 40


def test_a_book_without_a_benchmark_still_lists_with_no_gap(monkeypatch):
    db = _memory_db()
    user, _ = _book(db, 50, [1000, 1100], None)
    monkeypatch.setattr(paper_books, "passive_benchmark", lambda *_a, **_k: {"available": False})
    out = paper_books.books_overview(db, user.id)["books"][0]
    assert out["excess_pts"] is None and out["word"] == "No benchmark" and out["book_index"] == 110.0
    assert date.fromisoformat(out["start"])


def test_a_snapshot_day_without_a_close_uses_the_last_close_not_too_early(monkeypatch):
    db = _memory_db()
    user, p = _book(db, 45, [1000 + i for i in range(40)], None)
    start = p.inception_at.date()
    # closes stop on day 36: the last snapshots (days 37..39, a weekend or holiday) have none of their own
    monkeypatch.setattr(paper_books, "passive_benchmark", lambda *_a, **_k: {
        "available": True, "series": {(start + timedelta(days=i)).isoformat(): 1000 + 2 * i for i in range(37)}})
    out = paper_books.book_curve(db, p)
    assert out["word"] == "Behind MSCI World" and out["benchmark_index"] == 107.2
    # beyond the carry limit (5 days) the gap is unknown again
    monkeypatch.setattr(paper_books, "passive_benchmark", lambda *_a, **_k: {
        "available": True, "series": {(start + timedelta(days=i)).isoformat(): 1000 + 2 * i for i in range(31)}})
    assert paper_books.book_curve(db, p)["word"] == "Too early"


def test_a_retired_sleeve_is_not_listed_next_to_the_live_books(monkeypatch):
    db = _memory_db()
    user, p = _book(db, 10, [1000, 1010], None)
    old = PaperPortfolio(user_id=user.id, name="Old challenger", initial_cash=Decimal(1000), baseline_value=Decimal(1000),
                         inception_at=p.inception_at, mandate="advisor-challenger", managed_by="retired")
    db.add(old)
    db.commit()
    monkeypatch.setattr(paper_books, "passive_benchmark", lambda *_a, **_k: {"available": False, "series": {}})
    out = paper_books.books_overview(db, user.id)
    assert [b["name"] for b in out["books"]] == ["Sleeve"]
    assert out["retired_hidden"] == 1
