"""What a holding invests in (bonds, money market, gold ...), separate from the kind of instrument it is."""
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import asset_enrichment, instruments

from app.foundation.asset_class import ASSET_CLASSES, TARGET_BUCKET, asset_class_of, wrapper_from_name
from app.foundation.core.db import Base
from app.foundation.etf_classification import propagate_asset_types
from app.foundation.instrument_taxonomy import classify_instrument
from app.foundation.models.entities import (
    Asset,
    DkbAccount,
    DkbPosition,
    Holding,
    Instrument,
    Portfolio,
    PriceCache,
    User,
)
from app.foundation.portfolio_service import allocation_by_asset_class


@pytest.mark.parametrize(("asset_type", "name", "isin", "expected"), [
    ("stock", "Gold Fields Ltd", None, "equities"),
    ("etf", "iShares Core MSCI World UCITS ETF", "IE00B4L5Y983", "equities"),
    ("etf", "iShares Core Global Aggregate Bond UCITS ETF EUR Hedged", "IE00BDBRDM35", "bonds"),
    ("etf", "iShares € Govt Bond 1-3yr UCITS ETF", None, "bonds"),
    ("etf", "Xtrackers II EUR Overnight Rate Swap UCITS ETF", "LU0290358497", "money_market"),
    ("etf", "Xetra-Gold", "DE000A0S9GB0", "commodities"),
    ("etc", "iShares Physical Silver ETC", None, "commodities"),
    ("etc", "WisdomTree Physical Bitcoin", None, "crypto"),
    ("etc", "Some Physical Metal", None, "commodities"),
    ("etf", "Invesco CoinShares Blockchain UCITS ETF", None, "equities"),
    ("etf", "iShares STOXX Europe 600 Oil & Gas UCITS ETF", None, "equities"),
    ("etf", "iShares Developed Markets Property Yield UCITS ETF", None, "real_estate"),
    ("etf", "Vanguard LifeStrategy 60% Equity UCITS ETF", None, "mixed"),
    ("etf", "Vanguard FTSE All-World High Dividend Yield UCITS ETF", None, "equities"),
    ("etf", "BUNDESREP.DEUTSCHLAND ANL.V.2023(2033)", None, "bonds"),
    ("derivative", "Anything Put", None, "derivatives"),
    ("money_market", None, None, "money_market"),
    ("bond", "x", None, "bonds"),
    ("cash", None, None, "cash"),
    ("crypto", None, None, "crypto"),
    ("other", "Unknown thing", None, "other"),
    (None, None, None, "other"),
    ("etf", "Example € Cash UCITS ETF", None, "money_market"),
    ("etf", "Example Emerging Bond UCITS ETF", None, "bonds"),
    ("etf", "Example iBonds 2031 Term € Corporate UCITS ETF", None, "bonds"),
    ("other", "Example MSCI World UCITS ETF", None, "equities"),
])
def test_asset_class_of(asset_type, name, isin, expected):
    assert asset_class_of(asset_type, name, isin) == expected


@pytest.mark.parametrize(("name", "expected"), [
    ("Bundesobligation 2,40 % 2028", "bond"),
    ("Xetra-Gold", "etc"),
    ("Deka Anleihe Fonds", None),
    ("Example MSCI World UCITS ETF", "etf"),
    ("Apple Inc.", None),
    (None, None),
])
def test_wrapper_from_name(name, expected):
    assert wrapper_from_name(name) == expected


def test_every_class_has_a_target_decision():
    assert set(TARGET_BUCKET) == set(ASSET_CLASSES)


@pytest.mark.parametrize("name", ["Example € Cash UCITS ETF", "Example iBonds 2031 Term € Corporate UCITS ETF"])
def test_instrument_classifier_knows_cash_and_term_funds(name):
    assert classify_instrument("X.DE", name=name) in ("money_market", "bond")


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def test_registry_other_does_not_replace_a_more_specific_type():
    db = _memory_db()
    db.add(Asset(isin="DE000A0S9GB0", symbol="4GLD.DE", exchange="XETRA", name="Xetra-Gold", asset_type="other", currency="EUR"))
    db.add(Holding(portfolio_id="p", isin="DE000A0S9GB0", name="Xetra-Gold", asset_type="etc", quantity=1, currency="EUR"))
    db.flush()
    assert propagate_asset_types(db, ["DE000A0S9GB0"]) == {"DE000A0S9GB0": 0}


def test_instrument_without_a_known_class_is_unknown_not_a_fund():
    db = _memory_db()
    assert instruments.upsert(db, "sym:AAA.DE", symbols={"yahoo": "AAA.DE"}).asset_class == "unknown"


@pytest.mark.parametrize(("quote_type", "name", "expected"), [
    ("MUTUALFUND", "Some Fund", "fund"), ("CRYPTOCURRENCY", "Bitcoin EUR", "crypto"),
    ("", "Bundesanleihe 2,30 % 2033", "bond"), ("", "Example MSCI World UCITS ETF", "etf"), ("", "Thing", "other"),
])
def test_yahoo_fallback_types(monkeypatch, quote_type, name, expected):
    import yfinance

    monkeypatch.setattr(yfinance, "Ticker", lambda _isin: SimpleNamespace(info={"quoteType": quote_type, "longName": name}))
    db = _memory_db()
    asset_enrichment.classify_isin(db, SimpleNamespace(lookup_by_isin=lambda _isin: None), "XS0000000001")
    assert db.query(Asset).one().asset_type == expected


def test_allocation_counts_a_bond_fund_as_bonds():
    db = _memory_db()
    holdings = [Holding(portfolio_id="p", name=name, asset_type="etf", quantity=1, avg_buy_price=100, currency="EUR")
                for name in ("iShares Core MSCI World UCITS ETF", "iShares Core Global Aggregate Bond UCITS ETF")]
    db.add_all(holdings)
    db.flush()
    assert allocation_by_asset_class(holdings) == {"equities": pytest.approx(50.0), "bonds": pytest.approx(50.0)}


def test_allocation_counts_a_dollar_quote_as_dollars_and_a_synced_line_as_the_broker_does(monkeypatch):
    """2026-12-24: the split added closes up in each listing's own currency (1 USD = 1 EUR, 100 pence = 100 EUR)."""
    from datetime import date
    from decimal import Decimal

    db = _memory_db()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.flush()
    book = Portfolio(user_id=user.id, name="p", currency="EUR")
    account = DkbAccount(user_id=user.id, iban="DE00", type="depot", balance=Decimal("0"))
    db.add_all([book, account])
    db.flush()
    db.add(DkbPosition(account_id=account.id, isin="IE00B4L5Y983", name="iShares Core MSCI World UCITS ETF",
                       quantity=Decimal("10"), current_price=Decimal("80"), current_value=Decimal("800")))
    # The synced line's own ticker is quoted in pence: 10 x 6,900 would be 69,000 EUR.
    db.add(PriceCache(ticker="SWDA.L", date=date.today(), close=Decimal("6900"), currency="GBp", source="t"))
    db.add(PriceCache(ticker="AGGU", date=date.today(), close=Decimal("100"), currency="USD", source="t"))
    holdings = [
        Holding(portfolio_id=book.id, isin="IE00B4L5Y983", ticker="SWDA.L", name="iShares Core MSCI World UCITS ETF",
                asset_type="etf", quantity=10, avg_buy_price=50, currency="EUR", source="dkb_sync"),
        Holding(portfolio_id=book.id, ticker="AGGU", name="iShares Core Global Aggregate Bond UCITS ETF",
                asset_type="etf", quantity=10, avg_buy_price=90, currency="USD", source="manual"),
    ]
    db.add_all(holdings)
    db.commit()
    monkeypatch.setattr("app.foundation.fx_rates._spot_rate", lambda *a: 0.8)
    # 800 EUR at the bank, 10 x 100 USD x 0.8 = 800 EUR by hand.
    assert allocation_by_asset_class(holdings) == {"equities": pytest.approx(50.0), "bonds": pytest.approx(50.0)}


def test_fix_instrument_classes_only_touches_nameless_rows_without_evidence():
    from scripts.fix_instrument_classes import fix

    db = _memory_db()
    db.add(Instrument(key="sym:AAA.DE", asset_class="etf", symbols_json="{}"))
    db.add(Instrument(key="sym:EUNL.DE", name="MSCI World", asset_class="etf", symbols_json="{}"))
    db.flush()
    assert fix(db, apply=False) == ["sym:AAA.DE"]
    assert fix(db, apply=True) == ["sym:AAA.DE"]
    assert fix(db, apply=True) == []
