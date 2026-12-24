

def test_actor_only_mentions_are_not_the_holding():
    from app.decision.desk.newswire import _mentions

    assert not _mentions("Tesco PLC Extends Share Buyback Programme with Citigroup", "C", "Citigroup Inc")
    assert not _mentions("AlphaSense Secures $700 Million Funding Led by JPMorgan Chase", "JPM", "JPMorgan Chase & Co")
    assert not _mentions("JPMorgan Chase Downgrades Moog Inc. to Neutral", "JPM", "JPMorgan Chase & Co")
    assert not _mentions("BlackRock, Inc. Files Voting Rights Announcement for Brenntag SE", "BLK", "BlackRock Inc")
    assert not _mentions("Jefferies Upgrades Groupe ADP to 'Buy'", "ADP", "Automatic Data Processing")
    assert not _mentions("Barclays Maintains Overweight on Tesco", "BARC", "Barclays PLC")
    assert not _mentions("Morgan Stanley Reiterates 'Buy' Rating on Nvidia", "MS", "Morgan Stanley")
    assert not _mentions("Morgan Stanley Maintains Market Outperform on Uber", "MS", "Morgan Stanley")
    assert not _mentions("Raymond James Maintains Strong Buy on Nvidia", "RJF", "Raymond James Financial")
    assert not _mentions("Evercore ISI Group Maintains In-Line on Intel", "EVR", "Evercore Inc")
    assert not _mentions("Morgan Stanley Maintains Sector Outperform on Shopify", "MS", "Morgan Stanley")
    assert _mentions("Barclays Maintains Positive Outlook For The Year", "BARC", "Barclays PLC")
    assert _mentions("Goldman Sachs Adjusts Price Target on Johnson & Johnson", "JNJ", "Johnson & Johnson")
    assert _mentions("Nvidia Raises Full-Year Revenue Guidance", "NVDA", "NVIDIA Corp")
    assert _mentions("JPMorgan Chase Raises Dividend After Stress Test", "JPM", "JPMorgan Chase & Co")
    assert _mentions("Apple Files Patent Suit Against Rival", "AAPL", "Apple Inc")
    assert _mentions("Tesla Initiates Recall of 50,000 Vehicles", "TSLA", "Tesla Inc")
    assert _mentions("Microsoft Maintains Dividend After Strong Quarter", "MSFT", "Microsoft Corp")
    assert _mentions("Bank of Montreal Prices CAD 1.25 Billion in AT1 Capital Notes", "BMO", "Bank of Montreal")


def test_alpaca_item_unescapes_and_drops_unrelated_links():
    from app.foundation.news_wire import alpaca_item

    it = alpaca_item({"T": "n", "id": 1, "headline": "Goldman Adjusts Price Target on Johnson &amp; Johnson &#39;X&#39;",
                      "url": "https://glenbrook.com/payments-news/all-payments-news/", "symbols": ["JNJ"]})
    assert it and "&amp;" not in it.headline and "'X'" in it.headline and it.url is None
    ok = alpaca_item({"T": "n", "id": 2, "headline": "Bank of Montreal Prices Notes",
                      "url": "https://x.ca/bank-of-montreal-prices-notes-1", "symbols": ["BMO"]})
    assert ok and ok.url


def test_book_share_keeps_small_weights_visible():
    from app.decision.desk.newswire import _pct

    assert _pct(0.04) == "0.04 %" and _pct(2.34) == "2.3 %" and _pct(0.001) == "<0.01 %"


# -- research plan 2026-12-07: label decoding, analyst/insider caps, event type, wrong company -----------------


def test_rating_call_is_greedy_without_presence_penalty():
    from app.foundation.llm.local_llama import _build_completion_kwargs
    from app.foundation.llm.sampling import CLASSIFIER_SAMPLING

    kwargs = _build_completion_kwargs(None, 90, CLASSIFIER_SAMPLING)
    assert kwargs["temperature"] == 0.0 and kwargs["presence_penalty"] == 0.0 and kwargs["seed"] == 7
    assert kwargs["extra_body"] == {"top_k": 1}
    # the default path still leaves penalties to the server
    assert "presence_penalty" not in _build_completion_kwargs(None, 90)


def test_unknown_sampling_key_is_refused():
    import pytest

    from app.foundation.llm.local_llama import _build_completion_kwargs

    with pytest.raises(ValueError):
        _build_completion_kwargs(None, 90, {"max_tokens": 5})


def _wire(headline, symbols=("JNJ",), source="alpaca"):
    from app.foundation.news_wire import WireItem

    return WireItem(source=source, source_id="1", headline=headline, published_at=None, symbols=tuple(symbols))


def test_analyst_and_insider_items_are_capped_at_one():
    from app.decision.desk.newswire import Rating, apply_rules, rule_event

    for text, kind in [("Goldman Sachs Adjusts Price Target on Johnson & Johnson", "analyst"),
                       ("Jefferies Upgrades Groupe ADP to 'Buy'", "analyst"),
                       ("X Maintains Overweight on Y", "analyst"),
                       ("Insider Selling: CEO Sells 40,000 Shares", "insider"),
                       ("BlackRock, Inc. Files Voting Rights Announcement for Brenntag SE", "insider")]:
        assert rule_event(text) == kind, text
        assert apply_rules(_wire(text), Rating(3, "up", "company", 5, "other", True)).materiality == 1
    # an unrated analyst item is rated 1 as well (the unrated default would be sent for a holding)
    assert apply_rules(_wire("Citi Raises Price Target on Apple"), Rating(None, None, None, None)).materiality == 1
    # a real event is untouched
    for text in ("Nvidia Raises Full-Year Revenue Guidance", "Microsoft Maintains Dividend After Strong Quarter",
                 "Johnson & Johnson Recalls Talc Powder"):
        assert rule_event(text) is None
        r = Rating(3, "down", "company", 5, "legal_reg", True)
        assert apply_rules(_wire(text), r) is r


def test_sec_items_skip_the_rules():
    from app.decision.desk.newswire import Rating, apply_rules

    r = Rating(3, "down", "company", 0)
    assert apply_rules(_wire("8-K: price target mention", source="sec_8k"), r) is r


def test_rating_schema_accepts_old_replies_and_event_type():
    from app.decision.desk.newswire import parse_rating

    old = parse_rating('{"materiality": 2, "direction": "up", "scope": "company"}')
    assert old and old.event_type == "other" and old.about_symbols is True
    new = parse_rating('{"materiality": 1, "direction": "down", "scope": "company", "event_type": "mna", '
                       '"about_symbols": false}')
    assert new and new.event_type == "mna" and new.about_symbols is False
    assert parse_rating('{"materiality": 1, "direction": "down", "scope": "company", "event_type": "rumour"}') is None


def test_prompt_names_the_company_next_to_the_ticker():
    from app.decision.desk.newswire import _messages

    user = _messages(_wire("Eco Atlantic Oil & Gas Reports Results", symbols=("EOG",)), {"EOG": "EOG Resources"})[1]["content"]
    assert "EOG (EOG Resources)" in user


def test_ingest_stores_event_type_and_company_check(monkeypatch):
    import asyncio
    from datetime import UTC, datetime

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.decision.desk import newswire
    from app.foundation import news_wire
    from app.foundation.core.db import Base
    from app.foundation.models.entities import NewsWireItem

    from tests.desk_helpers import make_user  # noqa: PLC0415 - the helper the desk tests share

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    user = make_user(db)
    sent: list[str] = []
    monkeypatch.setattr("app.decision.desk.telegram.alert", lambda db_, uid, text, **kw: sent.append(text))
    ratings = {"1": newswire.Rating(3, "up", "company", 1, "earnings", False),
               "2": newswire.Rating(3, "up", "company", 1, "earnings", True)}

    async def rated(db_, item, names=None):
        return ratings[item.source_id]

    monkeypatch.setattr(newswire, "rate", rated)
    watch = newswire.Watch({"EOG": "holding:EOG"})
    watch.names = {"EOG": "EOG Resources"}
    now = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)
    wrong = news_wire.WireItem("alpaca", "1", "Eco Atlantic Oil & Gas Reports Drill Results", now, symbols=("EOG",))
    right = news_wire.WireItem("alpaca", "2", "EOG Resources Beats Estimates", now, symbols=("EOG",))
    # a headline that names neither the ticker nor the company is not the holding's news (rule, before the model)
    assert asyncio.run(newswire.ingest(db, user.id, wrong, watch, now=now)) == ""
    assert asyncio.run(newswire.ingest(db, user.id, right, watch, now=now)) == "sent"
    rows = {r.id: r for r in db.query(NewsWireItem).all()}
    assert rows["alpaca:1"].event_type == "earnings" and rows["alpaca:1"].about_symbols is False
    assert rows["alpaca:2"].about_symbols is True and len(sent) == 1


def test_sec_items_get_an_event_type_from_their_codes():
    from app.decision.desk.newswire import sec_rating
    from app.foundation.news_wire import WireItem

    def r(*codes):
        return sec_rating(WireItem("sec_8k", "1", "8-K: X", None, items=tuple(codes), cik="1"))

    assert r("2.02").event_type == "earnings" and r("5.02").event_type == "management"
    assert r("1.01").event_type == "mna" and r("7.01").event_type == "other"


def test_ingest_worker_ends_the_transaction_after_a_duplicate():
    """A duplicate's lookup used to leave the session "idle in transaction" until the next item arrived,
    holding a read lock on news_wire_items (it blocked a migration for 24 minutes on 2026-12-07)."""
    import asyncio
    from datetime import UTC, datetime

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.decision.desk import newswire
    from app.foundation import news_wire
    from app.foundation.core.db import Base
    from app.foundation.models.entities import NewsWireItem

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    item = news_wire.WireItem(source="alpaca", source_id="dup-1", headline="x",
                              published_at=datetime.now(UTC))
    db.add(NewsWireItem(id=item.id, source="alpaca", published_at=item.published_at,
                        received_at=item.published_at, headline="x", symbols="", relevance=""))
    db.commit()

    async def run() -> None:
        queue: asyncio.Queue = asyncio.Queue()
        await queue.put(item)
        await queue.put(None)
        await newswire._ingest_worker(db, "u1", queue)

    asyncio.run(run())
    assert not db.in_transaction()


def test_rate_persists_what_the_router_wrote_on_its_session(monkeypatch):
    """The router queues audit rows on the session it gets and never commits: rate() must commit them."""
    import asyncio
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    import app.foundation.llm as llm
    from app.decision.desk import newswire
    from app.foundation import news_wire
    from app.foundation.core.db import Base
    from app.foundation.models.entities import NewsWireItem

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autoflush=False, autocommit=False)()

    async def fake(session, **_kw):
        session.add(NewsWireItem(id="audit-1", source="x", published_at=datetime.now(UTC),
                                 received_at=datetime.now(UTC), headline="h", symbols="", relevance=""))
        return SimpleNamespace(content="not json")

    monkeypatch.setattr(llm, "router_call", fake)
    item = news_wire.WireItem(source="alpaca", source_id="a", headline="h", published_at=datetime.now(UTC))
    asyncio.run(newswire.rate(db, item))
    assert db.execute(select(NewsWireItem).where(NewsWireItem.id == "audit-1")).scalar_one_or_none() is not None


def test_rate_survives_a_failed_audit_commit(monkeypatch):
    """A failing audit write is rolled back and must not mask the rating."""
    import asyncio
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    import app.foundation.llm as llm
    from app.decision.desk import newswire
    from app.foundation import news_wire
    from app.foundation.core.db import Base
    from app.foundation.models.entities import NewsWireItem

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    now = datetime.now(UTC)
    db.add(NewsWireItem(id="same", source="x", published_at=now, received_at=now, headline="h", symbols="",
                        relevance=""))
    db.commit()

    async def fake(session, **_kw):
        session.add(NewsWireItem(id="same", source="x", published_at=now, received_at=now, headline="h",
                                 symbols="", relevance=""))
        return SimpleNamespace(content="not json")

    monkeypatch.setattr(llm, "router_call", fake)
    item = news_wire.WireItem(source="alpaca", source_id="a", headline="h", published_at=now)
    rating = asyncio.run(newswire.rate(db, item))
    assert rating.materiality is None


def test_idle_transaction_timeout_option(monkeypatch):
    from app.foundation.core.db import _session_options

    monkeypatch.setenv("DB_IDLE_TX_TIMEOUT_S", "60")
    assert _session_options() == {"options": "-c idle_in_transaction_session_timeout=60000"}
    monkeypatch.setenv("DB_IDLE_TX_TIMEOUT_S", "0")
    assert _session_options() == {}
    monkeypatch.setenv("DB_IDLE_TX_TIMEOUT_S", "30m")  # not a number: the default applies, the app still starts
    assert _session_options() == {"options": "-c idle_in_transaction_session_timeout=1800000"}


def test_wordier_broker_ratings_count_as_analyst_items():
    from app.decision.desk.newswire import rule_event

    for headline in ("RBC Capital Maintains Sector Perform on Apple", "Raymond James Reiterates Strong Buy on Nvidia",
                     "Evercore ISI Group Maintains In-Line on Intel"):
        assert rule_event(headline) == "analyst", headline
    assert rule_event("Apple keeps its supply chain in line with demand") is None
