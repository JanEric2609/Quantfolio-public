"""The instrument facts lookup (roadmap C1): one lookup, and the names it gives are the names paper orders always got."""
from datetime import UTC, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation.asset_lookup import find_asset
from app.foundation.core.db import Base
from app.foundation.instrument_names import resolve_instrument_name
from app.foundation.instrument_lookup import lookup
from app.foundation.models.entities import Asset, BrokerInstrument, DiscoverCandidate, ListingCurrency

ISIN = "IE00B4L5Y983"


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _legacy_name(db, ticker, isin=None):
    """The lookup order resolve_instrument_name had before the master (kept to pin parity)."""
    t = ticker.upper()
    asset = find_asset(db, isin=isin, symbol=t)
    if asset is not None and asset.name:
        return asset.name
    cand = (
        db.query(DiscoverCandidate.name)
        .filter(DiscoverCandidate.symbol == t, DiscoverCandidate.name.isnot(None))
        .order_by(DiscoverCandidate.id.desc())
        .first()
    )
    return cand[0] if cand and cand[0] else t


def _seed(db):
    db.add(Asset(isin=ISIN, symbol="EUNL.DE", exchange="XETRA", name="iShares Core MSCI World", asset_type="etf",
                 currency="EUR"))
    db.add(Asset(isin="US0378331005", symbol="AAPL", name="", currency="USD"))
    db.add(DiscoverCandidate(run_id="r1", symbol="AAPL", name="Apple Inc.", source="screen"))
    db.add(DiscoverCandidate(run_id="r1", symbol="NEWCO", name=None, source="screen"))
    db.add(ListingCurrency(symbol="EUNL.DE", currency="EUR", source="yahoo"))
    db.add(BrokerInstrument(source="trading212", ticker="EUNLd_EQ", isin=ISIN, currency="EUR",
                            synced_at=datetime.now(UTC)))
    db.commit()


def test_registry_asset_gives_every_field():
    db = _memory_db()
    _seed(db)
    inst = lookup(db, "eunl.de")
    assert inst.ticker == "EUNL.DE" and inst.name == "iShares Core MSCI World"
    assert inst.isin == ISIN and inst.asset_type == "etf" and inst.exchange == "XETRA"
    assert inst.base_currency == "EUR" and inst.quote_currency == "EUR"
    assert inst.trading212 == (("EUNLd_EQ", "EUR"),) and inst.in_registry


def test_name_falls_back_to_candidate_then_ticker():
    db = _memory_db()
    _seed(db)
    assert lookup(db, "AAPL").name == "Apple Inc."  # registry row has an empty name
    unknown = lookup(db, "NEWCO")
    assert unknown.name == "NEWCO" and not unknown.in_registry
    assert unknown.isin is None and unknown.trading212 == () and unknown.quote_currency is None


def test_given_isin_is_kept_when_registry_has_none():
    db = _memory_db()
    assert lookup(db, "XYZ", isin=ISIN).isin == ISIN


def test_resolve_instrument_name_unchanged():
    db = _memory_db()
    _seed(db)
    for ticker, isin in [("EUNL.DE", None), ("eunl.de", ISIN), ("AAPL", None), ("NEWCO", None), ("NOPE", None),
                         ("EUNL.DE", "XX0000000000")]:
        assert resolve_instrument_name(db, ticker, isin) == _legacy_name(db, ticker, isin)


def test_holding_asset_type_matches_its_owner_and_uses_the_isin_only():
    from app.foundation.instrument_lookup import holding_asset_type
    from app.foundation.instrument_taxonomy import resolve_holding_asset_type

    db = _memory_db()
    _seed(db)
    cases = [
        dict(isin=ISIN, symbol="EUNL.DE"),  # registry row by ISIN: authoritative
        dict(isin="XX0000000000", symbol="EUNL.DE"),  # unknown ISIN must not fall back to the symbol row
        dict(isin=None, symbol="AAPL", name="Apple Inc."),
        dict(isin=None, symbol="XEON.DE", name="Xtrackers II EUR Overnight Rate Swap"),
    ]
    for kw in cases:
        assert holding_asset_type(db, **kw) == resolve_holding_asset_type(db, **kw)
    assert holding_asset_type(db, isin=ISIN, symbol="EUNL.DE") == "etf"
    # a symbol-only registry row: the facts lookup may report it, the holding type must not use it
    db.add(Asset(symbol="ZZZ.DE", name="Zed Bond", asset_type="bond", currency="EUR"))
    db.commit()
    assert lookup(db, "ZZZ.DE", isin="XX0000000000").asset_type == "bond"
    kw = dict(isin="XX0000000000", symbol="ZZZ.DE")
    assert holding_asset_type(db, **kw) == resolve_holding_asset_type(db, **kw) == "stock"


def test_quote_currency_matches_its_owner_and_keeps_pence():
    from app.foundation.data_backbone.listing_currency import resolve_quote_currency
    from app.foundation.instrument_lookup import quote_currency

    db = _memory_db()
    _seed(db)
    db.add(ListingCurrency(symbol="BP.L", currency="GBp", source="yahoo"))
    db.commit()
    for sym, hint in [("EUNL.DE", None), ("BP.L", None), ("NEW.DE", "EUR"), ("AAPL", None), ("NEW.L", None)]:
        assert quote_currency(db, sym, hint=hint) == resolve_quote_currency(db, sym, hint=hint)
    assert quote_currency(db, "BP.L") == "GBp"
    assert quote_currency(None, "AAPL") == resolve_quote_currency(None, "AAPL")


def test_trading212_currency_prefers_eur_lines():
    db = _memory_db()
    _seed(db)
    db.add(BrokerInstrument(source="trading212", ticker="IWDAl_EQ", isin=ISIN, currency="USD",
                            synced_at=datetime.now(UTC)))
    db.commit()
    inst = lookup(db, "EUNL.DE")
    assert inst.trading212_currency == "EUR" and len(inst.trading212) == 2
    assert lookup(db, "NEWCO").trading212_currency is None
