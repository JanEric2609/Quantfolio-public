"""One list of paper books (roadmap C1 slice 1): the same book shows the same number on every surface."""
import pytest
from desk_helpers import make_user
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation.core.db import Base


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


@pytest.fixture
def api():
    from app.foundation.auth import current_user
    from app.foundation.core.db import get_db
    from app.main import app

    db = _memory_db()
    admin = make_user(db, "admin", "owner")
    guest = make_user(db, "user", "guest")
    state = {"user": admin}
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: state["user"]
    try:
        yield TestClient(app), db, admin, guest, state
    finally:
        app.dependency_overrides.clear()


def _by_key(client):
    resp = client.get("/api/books")
    assert resp.status_code == 200, resp.text
    return {b["key"]: b for b in resp.json()["books"]}, [b["key"] for b in resp.json()["books"]]


def test_books_come_in_one_fixed_order_with_one_card_shape(api):
    client, *_ = api
    books, keys = _by_key(client)
    core = ["paper", "llm", "mandates", "desk", "algo"]
    assert [k for k in keys if k in core] == core  # a book of one deployment may sit between them
    for b in books.values():
        assert set(b) == {"key", "title", "to", "tone", "status", "available", "stat", "line", "data"}
        assert b["to"].startswith("/") and b["tone"] in ("good", "watch", "off")


def test_same_book_same_number_on_every_surface(api):
    client, *_ = api
    books, _ = _by_key(client)
    paper = client.get("/api/paper-portfolio/").json()
    assert books["paper"]["stat"]["value"] == paper["total_return_pct"]
    assert books["paper"]["data"]["total_value"] == paper["total_value"]
    assert books["paper"]["data"]["holding_count"] == paper["holding_count"]
    ladder = client.get("/api/graduation/ladder").json()
    assert books["llm"]["data"]["satellite_weight_pct"] == ladder["satellite_weight_pct"]
    desk = client.get("/api/desk/status").json()
    assert books["desk"]["data"]["open_live"] == desk["usage_today"]["open_live"]
    assert books["desk"]["data"]["max_open_live"] == desk["usage_today"]["max_open_live"]
    assert books["desk"]["data"]["cells"] == len(client.get("/api/desk/scorecard").json()["cells"])
    algo = client.get("/api/algo/overview").json()
    assert books["algo"]["data"]["paper_cells"] == len(algo["paper_cells"])
    assert books["algo"]["data"]["funded_candidates"] == algo["funded_candidates"]


def test_paper_line_says_holdings_without_a_benchmark_and_ahead_or_behind_with_one(monkeypatch, api):
    from app.interface.api import books as books_api

    client, *_ = api
    base = {"total_return_pct": 0.05, "total_value": 12345.6, "currency": "EUR", "holding_count": 3}
    monkeypatch.setattr(books_api, "get_summary", lambda *_a: {**base, "benchmark": {"available": True, "excess_return_pct": 0.012}})
    assert _by_key(client)[0]["paper"]["line"] == "12,346 EUR, ahead of MSCI World by 1.2 pts"
    monkeypatch.setattr(books_api, "get_summary", lambda *_a: {**base, "benchmark": {"available": True, "excess_return_pct": -0.03}})
    assert "behind MSCI World by 3.0 pts" in _by_key(client)[0]["paper"]["line"]
    monkeypatch.setattr(books_api, "get_summary", lambda *_a: {**base, "benchmark": {"available": False}})
    assert _by_key(client)[0]["paper"]["line"] == "12,346 EUR, 3 holdings"


def test_a_guest_does_not_see_the_admin_only_desk(api):
    client, _db, _admin, guest, state = api
    state["user"] = guest
    _books, keys = _by_key(client)
    assert "desk" not in keys and "paper" in keys


def test_a_book_that_fails_shows_unavailable_and_the_rest_still_load(monkeypatch, api):
    from app.interface.api import books as books_api

    def boom(*_a):
        raise RuntimeError("provider down")

    client, *_ = api
    monkeypatch.setattr(books_api, "_CORE", [books_api._Source(1, "paper", "Paper portfolio", "/paper/portfolio", boom),
                                             books_api._Source(2, "mandates", "Mandates", "/mandates", books_api._mandates)])
    books, keys = _by_key(client)
    assert keys[:2] == ["paper", "mandates"]
    assert books["paper"]["available"] is False and books["paper"]["status"] == "Unavailable" and books["paper"]["tone"] == "off"
    assert books["mandates"]["available"] is True


def test_a_registered_source_is_placed_by_its_order_and_a_none_is_unavailable(monkeypatch, api):
    from app.interface.api import books as books_api

    client, *_ = api
    monkeypatch.setattr(books_api, "_EXTRA", [])
    books_api.register_book_source(5, "extra", "Extra", "/extra")(lambda _db, _u: books_api.book("extra", "Extra", "/extra", "good", "Fine"))
    books_api.register_book_source(0, "first", "First", "/first")(lambda _db, _u: None)
    books, keys = _by_key(client)
    assert keys[0] == "first" and books["first"]["status"] == "Unavailable"
    assert keys.index("extra") > keys.index("desk") and books["extra"]["status"] == "Fine"


def test_mandates_card_counts_the_rule_sets_the_mandates_page_lists(api):
    from app.foundation.models.entities import PaperPortfolio

    client, db, admin, *_ = api
    empty = _by_key(client)[0]["mandates"]
    assert empty["stat"]["value"] == 0 and empty["status"] == "Not started" and empty["tone"] == "off"
    for m in ("A", "B"):
        db.add(PaperPortfolio(user_id=admin.id, mandate=m, name=f"Mandate {m}"))
    db.commit()
    card = _by_key(client)[0]["mandates"]
    listed = client.get("/api/llm-portfolio/").json()
    assert card["stat"] == {"label": "Rule sets", "kind": "count", "value": len(listed)}
    assert len(listed) == 2
    assert card["data"]["rule_sets"] == 2 and card["status"] == "Comparing"
