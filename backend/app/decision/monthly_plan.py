"""This month's plan: where the monthly contribution goes, and whether anything else changes.

The answer to the one question the owner actually has each month. The book is
split into three sleeves (docs/archive/audits/2026-09-24-why-it-does-not-work §6-§7):

* **core** - broad global equity ETFs (the passive core). The benchmark; needs
  no evidence.
* **tilt** - documented factor premia via cheap UCITS ETFs, capped by the
  tracking-error budget ("tight" = 15 %). Allowed only once a prior-informed
  backtest on the JKP panel passes (Phase 3).
* **satellite** - single stocks. Its target is what the capital ladder allows
  (ADR 0025): 0 % on paper, a small tuition weight, then 10 % and 15 % as a
  candidate's paper record builds evidence, never above ``plan_satellite_max_pct``
  (the hard ceiling, 20 % by default). The picks are the funding candidate's
  paper holdings, scaled to that weight; bought in lumps large enough that the
  broker's flat order fee stays small.

How new money reaches the book is the owner's choice (``plan_contribution_mode``,
``plan_broker``): a standing savings plan, or orders placed by hand each month,
at DKB, Scalable Capital or Trading 212. Every action names its broker and that
broker's fee; "auto" picks the cheapest synced depot for each buy (Trading 212
only for an ISIN its instrument list offers), and a sale is made at the depot
that holds the position (FIFO runs per depot). Positions at every broker,
and those entered by hand under Portfolio -> Holdings, all count toward the
sleeves.

The plan also reads what already runs: the savings plans synced from Scalable
(sorted into sleeves, so the plan never asks for a plan that exists) and the
cash above the owner's fixed emergency reserve (``emergency_reserve_eur``),
offered as an optional one-off buy. Giro money is never counted.

Allocation is contribution-first: new money goes to whichever sleeve is below
target. A sale is proposed only when an unlocked sleeve drifts more than the
band (``plan_drift_band_pp``) above its target and a year of contributions
would not bring it back, because every sale is a taxable event under German
law. Until a sleeve is unlocked its target is 0 %, so the usual answer is "the
savings plan runs as usual, nothing else to do" (or "buy the core", without
one). Existing positions in a
locked sleeve are left alone, never sold.

Only evidence sets a target (report Phase 4): the tilt from a passing
factor-premia card, the satellite from the capital ladder (ADR 0025). The lab
evidence gate no longer unlocks the satellite; it only decides whether a lab
strategy may become a ladder candidate. Nothing else, the LLM loop included,
emits target weights for the real book.

Advisory only. Nothing here places orders.
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.foundation.lang import day, num, tr, use_lang
from app.foundation.allocation import allocate_contribution, drift_sales
from app.foundation.broker_fees import SAVINGS_PLAN_FEE_EUR, order_fee_eur
from app.foundation.broker_instruments import Trading212Listings
from app.foundation.broker_status import load_raw
from app.foundation.factor_evidence import TILT_EVIDENCE_REGION, latest_evidence_gate, latest_factor_evidence_cards
from app.foundation.fx_rates import convert as fx_convert
from app.foundation.live_positions import BROKER_SOURCES, live_positions, manual_holdings_filter
from app.foundation.models.entities import BrokerSyncLog, ConnectedAccount, DkbAccount, Holding, Portfolio
from app.foundation.portfolio_utils import holding_market_value
from app.foundation.settings import get_public_settings
from app.decision.fund_tracking import stored_peer_td
from app.decision.monthly_plan_funds import ACC_DIST_NOTE, ACC_DIST_NOTE_DE, CANDIDATES, suggest_all
from app.decision.plan_rules import MIX_NOTE, MIX_NOTE_DE

logger = logging.getLogger(__name__)

# Broad, market-cap-weighted global equity ETFs, and the emerging-markets funds
# that complete a world ETF (MSCI World + EM is the ACWI). Any of these counts
# as core: holding the "wrong" world ETF is not worth a taxable switch.
CORE_ETF_ISINS: dict[str, str] = {
    "IE00B4L5Y983": "iShares Core MSCI World (Acc)",
    "IE00B0M62Q58": "iShares MSCI World (Dist)",
    "IE00BJ0KDQ92": "Xtrackers MSCI World 1C",
    "IE00BFY0GT14": "SPDR MSCI World",
    "IE00B6R52259": "iShares MSCI ACWI (Acc)",
    "IE00B3YLTY66": "SPDR MSCI ACWI IMI",
    "IE00BK5BQT80": "Vanguard FTSE All-World (Acc)",
    "IE00B3RBWM25": "Vanguard FTSE All-World (Dist)",
    "IE00BKM4GZ66": "iShares Core MSCI Emerging Markets IMI (Acc)",
    "IE00B4L5YC18": "iShares MSCI Emerging Markets (Acc)",
    "IE00BTJRMP35": "Xtrackers MSCI Emerging Markets 1C",
    "IE00BK5BR733": "Vanguard FTSE Emerging Markets (Acc)",
    "IE00B3VVMM84": "Vanguard FTSE Emerging Markets (Dist)",
}

# Look-through: the emerging-markets share of each core fund, approximate.
# World funds hold none, the all-world indices about a tenth, EM funds all.
CORE_EM_SHARE: dict[str, float] = {
    "IE00B4L5Y983": 0.0, "IE00B0M62Q58": 0.0, "IE00BJ0KDQ92": 0.0, "IE00BFY0GT14": 0.0,
    "IE00B6R52259": 0.10, "IE00B3YLTY66": 0.10, "IE00BK5BQT80": 0.10, "IE00B3RBWM25": 0.10,
    "IE00BKM4GZ66": 1.0, "IE00B4L5YC18": 1.0, "IE00BTJRMP35": 1.0, "IE00BK5BR733": 1.0, "IE00B3VVMM84": 1.0,
}
# Emerging markets' weight in the world market (MSCI ACWI, FTSE All-World).
WORLD_EM_SHARE_PCT = 10.0

SLEEVES = ("core", "tilt", "satellite")
SLEEVE_LABELS = {"core": "Core", "tilt": "Factor tilt", "satellite": "Stock picks"}
SLEEVE_LABELS_DE = {"core": "Kern", "tilt": "Faktor-Anteil", "satellite": "Einzelaktien"}

# Where and how the monthly contribution is invested (plan settings).
CONTRIBUTION_MODES = ("savings_plan", "manual_orders")
# In tie order: "auto" picks the cheapest, and an equal fee goes to the first.
BROKERS = ("dkb", "scalable", "trading212")
BROKER_CHOICES = ("auto", *BROKERS)
BROKER_LABELS = {"dkb": "DKB", "scalable": "Scalable Capital", "trading212": "Trading 212"}
# Where an order's money has to be first.
BROKER_CASH_ACCOUNTS_DE = {"dkb": "DKB-Girokonto", "scalable": "Scalable-Verrechnungskonto",
                           "trading212": "Trading-212-Verrechnungskonto"}
BROKER_CASH_ACCOUNTS = {"dkb": "DKB giro account", "scalable": "Scalable cash account",
                        "trading212": "Trading 212 cash account"}

# Savings-plan frequencies as Scalable reports them, in executions per month.
FREQUENCY_PER_MONTH = {
    "DAILY": 252 / 12,  # Trading 212 runs a daily plan on trading days
    "WEEKLY": 52 / 12,
    "BIWEEKLY": 26 / 12,
    "EVERY_TWO_WEEKS": 26 / 12,
    "MONTHLY": 1.0,
    "EVERY_TWO_MONTHS": 0.5,
    "BIMONTHLY": 0.5,
    "QUARTERLY": 1 / 3,
    "HALF_YEARLY": 1 / 6,
    "SEMI_ANNUALLY": 1 / 6,
    "YEARLY": 1 / 12,
    "ANNUALLY": 1 / 12,
}

# Fees live in foundation/broker_fees.py (SAVINGS_PLAN_FEE_EUR, order_fee_eur).
SATELLITE_BROKER_LABELS = {"dkb": "DKB", "scalable": "Scalable Capital", "trading212": "Trading 212"}
# Synced brokers that report savings plans.
PLANS_SOURCES: tuple[str, ...] = ("scalable", "trading212")

# A plan whose next execution lies further back than this is treated as not
# running (sc sends no paused flag): listed, but left out of the totals.
OVERDUE_PLAN_DAYS = 3


@dataclass
class SleeveState:
    key: str
    label: str
    current_eur: float
    current_pct: float
    target_pct: float
    max_pct: float
    unlocked: bool
    status: str
    contribution_eur: float = 0.0
    after_eur: float = 0.0
    after_pct: float = 0.0
    positions: list[dict[str, Any]] = field(default_factory=list)
    # Proposed only past the drift band; the proceeds go to the other sleeves.
    sale_eur: float = 0.0
    reinvest_eur: float = 0.0
    # What a full rebalance to target would sell here and this plan does not (the new money closes the gap).
    avoided_sale_eur: float = 0.0


@dataclass
class PlanAction:
    sleeve: str
    kind: str  # "savings_plan" | "order" | "sale"
    amount_eur: float
    instrument: str
    ticker: str | None
    isin: str | None
    note: str
    # Where to place it: a buy at the plan's broker, a sale at the depot that
    # holds the position (None for a holding entered by hand).
    broker: str | None = None
    broker_label: str | None = None
    # The depot a sale comes from (several depots at one broker).
    account_id: str | None = None


def _as_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _isin_list(value: Any) -> set[str]:
    if isinstance(value, str):
        items = value.replace(";", ",").split(",")
    elif isinstance(value, (list, tuple, set)):
        items = list(value)
    else:
        items = []
    return {str(i).strip().upper() for i in items if str(i).strip()}


def plan_settings(db: Session) -> dict[str, Any]:
    """Resolve the plan's inputs from public settings (with defaults)."""
    s = get_public_settings(db)
    core_isin = str(s.get("passive_core_isin") or "IE00B4L5Y983").upper()
    core_isins = set(CORE_ETF_ISINS) | {core_isin} | _isin_list(s.get("plan_core_isins"))
    mode = str(s.get("plan_contribution_mode") or "savings_plan")
    broker = str(s.get("plan_broker") or "auto").lower()
    return {
        "contribution_mode": mode if mode in CONTRIBUTION_MODES else "savings_plan",
        "broker": broker if broker in BROKER_CHOICES else "auto",
        "emergency_reserve_eur": max(0.0, _as_float(s.get("emergency_reserve_eur"), 0.0)),
        "contribution_eur": max(0.0, _as_float(s.get("monthly_contribution_eur"), 1000.0)),
        "tilt_max_pct": min(100.0, max(0.0, _as_float(s.get("plan_tilt_max_pct"), 15.0))),
        "satellite_max_pct": min(100.0, max(0.0, _as_float(s.get("plan_satellite_max_pct"), 20.0))),
        "min_order_eur": max(0.0, _as_float(s.get("plan_min_order_eur"), 1000.0)),
        "drift_band_pp": min(100.0, max(0.0, _as_float(s.get("plan_drift_band_pp"), 5.0))),
        "core_ticker": str(s.get("passive_core_ticker") or "EUNL.DE").upper(),
        "core_isin": core_isin,
        "core_isins": core_isins,
        "tilt_isins": _isin_list(s.get("plan_tilt_isins")) - core_isins,
    }


def _pct(value: float) -> str:
    return f"{num(value * 100, '+.1f')} %"


def _tilt_evidence(db: Session, cfg: dict[str, Any]) -> tuple[bool, str, bool]:
    """Whether the tilt may receive money, from the latest world factor-premia run.

    Returns (unlocked, reason, evidence_passed): a pass without a chosen fund is
    "passed but not unlocked". Needs both a passing evidence card and a factor ETF the owner chose
    (``plan_tilt_isins``): the evidence says a premium exists, not which fund
    to buy, and no money moves into an instrument nobody picked.
    """
    cards = latest_factor_evidence_cards(db, TILT_EVIDENCE_REGION)
    if not cards:
        return False, (
            tr(f"No factor tilt has been tested on {TILT_EVIDENCE_REGION} data yet. Run the "
               "factor-premia study on the JKP data (python -m app.lab.factor_premia) to grade "
               "value, momentum and the rest.",
               "Noch kein Faktor-Anteil wurde auf Weltdaten geprüft. Dafür die Faktorprämien-Studie auf den "
               "JKP-Daten starten (python -m app.lab.factor_premia).")
        ), False
    passing = sorted(
        (c for c in cards if c.get("passed")),
        key=lambda c: c.get("net_expected_annual") or 0.0,
        reverse=True,
    )
    if not passing:
        return False, (
            tr(f"None of the {len(cards)} pre-registered factor strategies passed on "
               f"{cards[0].get('region', 'the JKP')} data, so the tilt stays at 0 %.",
               f"Keine der {len(cards)} vorab festgelegten Faktorstrategien hat bestanden; der Faktor-Anteil bleibt bei 0 %.")
        ), False
    best = passing[0]
    names = ", ".join(c.get("label", c.get("strategy", "?")) for c in passing)
    net = best.get("net_expected_annual")
    expected = (tr(f" (expected {_pct(net)} a year over the core after decay, costs and tax)",
                   f" (erwartet {_pct(net)} pro Jahr gegenüber dem Kern, nach Abnutzung, Kosten und Steuer)")
                if net is not None else "")
    if not cfg["tilt_isins"]:
        return False, (
            tr(f"{names} passed the evidence check{expected}, but no tilt fund is chosen, so the target "
               f"stays at 0 %. Set one in Plan settings to use it: add the ISIN of {best.get('etf_hint', 'a factor ETF')} "
               "(comma-separated for more than one; the tilt money is shared equally).",
               f"{names} hat die Evidenzprüfung bestanden{expected}, aber es ist kein Fonds gewählt; das Ziel bleibt "
               "bei 0 %. In den Plan-Einstellungen die ISIN eines passenden Faktor-ETFs eintragen (mehrere mit Komma; "
               "das Geld wird gleich verteilt).")
        ), True
    return True, tr(f"Unlocked: {names} passed the evidence check{expected}.",
                    f"Freigegeben: {names} hat die Evidenzprüfung bestanden{expected}."), True


def _tilt_instrument(held: list[dict[str, Any]], isin: str | None) -> str:
    for h in held:
        if isin and h["isin"] == isin and h.get("name"):
            return str(h["name"])
    return tr("Factor ETF", "Faktor-ETF")


def _split_tilt(
    held: list[dict[str, Any]], tilt_isins: set[str], amount: float,
) -> list[tuple[str | None, float]]:
    """Share the tilt money equally across the chosen factor ETFs.

    A combined strategy such as value + momentum means one ETF per leg, half
    each. Money goes first to whichever ETF is furthest below its equal share,
    so the legs converge without selling. Returns (isin, amount) pairs with a
    positive amount, in ISIN order.
    """
    if not tilt_isins:
        return [(None, amount)]
    current = {isin: 0.0 for isin in tilt_isins}
    for h in held:
        if h["isin"] in current:
            current[h["isin"]] += h["value_eur"]
    equal = {isin: 100.0 / len(current) for isin in current}
    split = allocate_contribution(current, equal, amount)
    return [(isin, split[isin]) for isin in sorted(split) if split[isin] > 0]


EVIDENCE_STALE_DAYS = 14


def gate_freshness(gate: dict[str, Any] | None, now: datetime) -> dict[str, Any] | None:
    """When the evidence gate last ran, over how many trials, and whether that is stale."""
    if gate is None:
        return None
    computed = gate.get("computed_at")
    stale = False
    day: str | None = None
    if computed:
        try:
            ts = datetime.fromisoformat(str(computed))
            ts = ts if ts.tzinfo else ts.replace(tzinfo=UTC)
            stale = (now - ts).days > EVIDENCE_STALE_DAYS
            day = ts.date().isoformat()
        except ValueError:
            pass
    return {"computed_at": computed, "as_of": day, "n_trials": gate["n_trials"], "stale": stale}


def _satellite_evidence(db: Session, now: datetime) -> tuple[bool, str, str | None, dict[str, Any] | None]:
    """Whether the satellite may receive money, from the latest evidence-gate run.

    Returns (unlocked, reason, broker, freshness). The gate (``app.lab.evidence_gate``)
    grades every mined score's after-tax satellite by Deflated Sharpe and PBO;
    only a passing mined score unlocks it, and its broker variant sets the fee.
    """
    gate = latest_evidence_gate(db, TILT_EVIDENCE_REGION)
    if gate is None:
        return False, (
            "No stock-picking strategy has been through the evidence gate yet. Run the "
            "pooled model, the satellite simulation and the gate on the JKP data "
            "(python -m app.lab.pooled_model, app.lab.satellite, app.lab.evidence_gate)."
        ), None, None
    fresh = gate_freshness(gate, now)
    assert fresh is not None
    when = f" (as of {fresh['as_of']}{', out of date: it is re-checked weekly' if fresh['stale'] else ''})" if fresh["as_of"] else ""
    if not gate["satellite_unlocked"] or not gate["unlocked_by"]:
        return False, (
            "No stock-picking strategy passed the evidence gate (Deflated Sharpe against "
            f"{gate['n_trials']} trials, then the backtest-overfitting test){when}: {gate['reason']}"
        ), None, fresh
    best = str(gate["unlocked_by"][0])
    broker = best.split(":", 1)[0]
    return True, f"Unlocked{when}: {gate['reason']}", broker, fresh


def _ladder_satellite(
    db: Session, user_id: str | None, now: datetime, cap_pct: float
) -> tuple[float, str, dict[str, Any] | None]:
    """(target percent, reason, funding) from the capital ladder (ADR 0025)."""
    if user_id is None:
        return 0.0, tr("No user: the capital ladder is per owner.", "Kein Benutzer: Die Kapitalleiter gehört zum Eigentümer."), None
    try:
        from app.foundation.capital_ladder import ladder_funding

        funding = ladder_funding(db, user_id, today=now.date())
    except Exception:  # noqa: BLE001 - no ladder state means no satellite money
        logger.error("monthly plan: capital ladder unavailable", exc_info=True)
        return 0.0, tr("The capital ladder could not be read, so the satellite stays at 0 %.",
                       "Die Kapitalleiter konnte nicht gelesen werden; Einzelaktien bleiben bei 0 %."), None
    if funding is None or funding["weight_pct"] <= 0:
        return 0.0, tr(
            "No candidate is past the Paper stage of the capital ladder, so stock picks get 0 %. "
            "A candidate needs 126 trading days of paper returns against MSCI World with no harm signal.",
            "Noch kein Kandidat ist über die Papierstufe der Kapitalleiter hinaus, daher bekommen Einzelaktien 0 %. "
            "Ein Kandidat braucht 126 Handelstage Papierrenditen gegen den MSCI World ohne Warnsignal."
        ), funding
    target = min(float(funding["weight_pct"]), cap_pct)
    llm = funding["slot"] == "llm"
    who = "the LLM advisor" if llm else "the rules control (Mandate B)"
    who_de = "der LLM-Berater" if llm else "die Regel-Kontrolle (Mandat B)"
    below = target < float(funding["weight_pct"])
    capped = f", capped at your {cap_pct:g} % ceiling" if below else ""
    capped_de = f", begrenzt auf Ihre Obergrenze von {num(cap_pct, 'g')} %" if below else ""
    return target, tr(
        f"Capital ladder: {who} is at stage {funding['stage']} ({funding['stage_name']}) as of "
        f"{funding['as_of']}, which allows {funding['weight_pct']:.1f} % in stock picks{capped}.",
        f"Kapitalleiter: {who_de} steht seit dem {day(str(funding['as_of']))} auf Stufe {funding['stage']}; das "
        f"erlaubt {num(funding['weight_pct'], '.1f')} % in Einzelaktien{capped_de}."
    ), funding


def evidence_state(db: Session, now: datetime | None = None, *, user_id: str | None = None) -> dict[str, Any]:
    """Which sleeves may receive money, and why.

    The tilt reads the latest factor-premia evidence cards (Phase 3); the
    satellite reads the capital ladder (ADR 0025) and needs *user_id*. The
    latest lab evidence-gate run is still reported, for display. This is the
    single seam evidence is wired into: nothing else may set a target weight
    for the real book.
    """
    ref = now or datetime.now(UTC)
    cfg = plan_settings(db)
    tilt_unlocked, tilt_reason, tilt_passed = _tilt_evidence(db, cfg)
    _gate_unlocked, gate_reason, gate_broker, gate = _satellite_evidence(db, ref)
    target, reason, funding = _ladder_satellite(db, user_id, ref, cfg["satellite_max_pct"])
    return {
        "tilt_unlocked": tilt_unlocked,
        "tilt_reason": tilt_reason,
        "tilt_evidence_passed": tilt_passed,
        "satellite_unlocked": target > 0,
        "satellite_reason": reason,
        "satellite_broker": gate_broker,
        "satellite_gate": gate,
        # The lab gate no longer unlocks the satellite (ADR 0025); its verdict
        # is still shown: it decides who may become a ladder candidate.
        "satellite_gate_reason": gate_reason,
        "satellite_target_pct": target,
        "satellite_ladder": funding,
    }


def _holdings(
    db: Session, user_id: str, cfg: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], datetime | None]:
    """The real book: synced broker positions (DKB, Scalable) plus holdings entered by hand.

    A hand-entered holding (any ``Holding`` not mirrored from a broker sync) is
    valued like the wealth summary values it:
    latest cached price, else cost. One without an ISIN is matched to the core
    by the core ticker.
    """
    out: list[dict[str, Any]] = []
    synced: datetime | None = None
    for p in live_positions(db, user_id):
        out.append({
            "isin": (p.isin or "").upper(),
            "ticker": p.ticker,
            "name": p.name,
            "value_eur": float(p.value),
            "cost_eur": float(p.avg_buy_price * p.quantity) if p.avg_buy_price is not None else None,
            "broker": p.source,
            "account_id": p.account_id,
        })
        if p.last_synced is not None:
            ts = p.last_synced if p.last_synced.tzinfo else p.last_synced.replace(tzinfo=UTC)
            synced = ts if synced is None or ts > synced else synced

    portfolio = db.query(Portfolio).filter(Portfolio.user_id == user_id).first()
    manual = (
        db.query(Holding)
        .filter(Holding.portfolio_id == portfolio.id, manual_holdings_filter())
        .all()
        if portfolio is not None else []
    )
    for h in manual:
        isin = (h.isin or "").upper()
        if not isin and cfg and (h.ticker or "").upper() == cfg["core_ticker"]:
            isin = cfg["core_isin"]
        out.append({
            "isin": isin,
            "ticker": h.ticker,
            "name": h.name,
            "value_eur": float(holding_market_value(db, h)),
            # Booked in the holding's own currency; in EUR like its value, so
            # the gain share compares like with like.
            "cost_eur": (
                fx_convert(float(h.avg_buy_price * h.quantity), (h.currency or "EUR"), "EUR", db)
                if h.avg_buy_price is not None else None
            ),
            "broker": None,
            "account_id": None,
        })
    return out, synced


def connected_brokers(db: Session, user_id: str) -> list[str]:
    """Brokers with a synced depot, in ``BROKERS`` order."""
    out: list[str] = []
    if db.query(DkbAccount.id).filter(DkbAccount.user_id == user_id, DkbAccount.type == "depot").first():
        out.append("dkb")
    sources = {a.source for a in _broker_depots(db, user_id)}
    out.extend(b for b in BROKERS if b != "dkb" and b in sources)
    return out


def _broker_depots(db: Session, user_id: str) -> list[ConnectedAccount]:
    return (
        db.query(ConnectedAccount)
        .filter(
            ConnectedAccount.user_id == user_id,
            ConnectedAccount.source.in_(BROKER_SOURCES),
            ConnectedAccount.account_type == "depot",
        )
        .order_by(ConnectedAccount.created_at)
        .all()
    )


def depot_label(db: Session, broker: str, account_id: str) -> str:
    """Name one depot when a broker holds the position in more than one."""
    if broker == "dkb":
        dkb = db.get(DkbAccount, account_id)
        iban = (dkb.iban or "") if dkb is not None else ""
        return tr(f"DKB depot …{iban[-4:]}", f"DKB-Depot …{iban[-4:]}") if iban else tr("DKB depot", "DKB-Depot")
    account = db.get(ConnectedAccount, account_id)
    return account.name if account is not None and account.name else BROKER_LABELS.get(broker, broker)


def buy_broker(
    cfg: dict[str, Any], connected: list[str], kind: str, amount: float, name: str | None = None,
    *, isin: str | None = None, t212: Trading212Listings | None = None,
) -> str:
    """The broker a buy goes to: the owner's choice, or the cheapest synced depot.

    Trading 212 is a candidate only for an ISIN its instrument list (*t212*)
    offers; its fee depends on the line's currency.
    """
    if cfg["broker"] in BROKERS:
        return cfg["broker"]
    candidates = [
        b for b in connected
        if b != "trading212" or (t212 is not None and t212.listed(isin))
    ] or [b for b in connected if b != "trading212"] or ["dkb"]

    def fee(broker: str) -> float:
        if kind == "savings_plan":
            return SAVINGS_PLAN_FEE_EUR[broker]
        currency = t212.currency(isin) if broker == "trading212" and t212 is not None else None
        return order_fee_eur(broker, amount, name, currency=currency)

    return min(candidates, key=lambda b: (fee(b), BROKERS.index(b)))


def _plan_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _plan_sleeve(item: dict[str, Any], isin: str, cfg: dict[str, Any]) -> str:
    """A plan's sleeve; a pie's is the one most of its last run went into."""
    holdings = item.get("holdings")
    if not isinstance(holdings, dict) or not holdings:
        return classify(isin, cfg)
    weight: dict[str, float] = {}
    for held, amount in holdings.items():
        sleeve = classify(str(held).upper(), cfg)
        weight[sleeve] = weight.get(sleeve, 0.0) + _as_float(amount, 0.0)
    return max(weight, key=lambda s: weight[s])


def running_savings_plans(
    db: Session, user_id: str, cfg: dict[str, Any], *, today: date | None = None,
) -> list[dict[str, Any]]:
    """The savings plans each synced broker runs, with their sleeve and monthly amount.

    ``monthly_eur`` is None for a frequency the plan does not know; such a plan
    is listed but left out of the totals. A plan is ``running`` unless sc marks
    it paused or its next execution date is more than ``OVERDUE_PLAN_DAYS`` in
    the past; a plan that is not running is listed with its reason but also
    left out of the totals.
    """
    today = today or datetime.now(UTC).date()
    out: list[dict[str, Any]] = []
    for account in _broker_depots(db, user_id):
        for item in load_raw(account).get("savings_plans") or []:
            if not isinstance(item, dict):
                continue
            amount = _as_float(item.get("amount"), 0.0)
            if amount <= 0:
                continue
            frequency = str(item.get("frequency") or "MONTHLY").upper()
            per_month = FREQUENCY_PER_MONTH.get(frequency)
            isin = str(item.get("isin") or "").upper()
            next_date = _plan_date(item.get("next_execution_date"))
            not_running: str | None = None
            if item.get("paused") is True:
                not_running = "paused"
            elif next_date is not None and (today - next_date).days > OVERDUE_PLAN_DAYS:
                not_running = "overdue"
            rate = _decimal_or_none(item.get("dynamization_rate"))
            out.append({
                "broker": account.source,
                "broker_label": BROKER_LABELS.get(account.source, account.institution or account.source),
                "name": str(item.get("name") or isin or tr("Savings plan", "Sparplan")),
                "isin": isin or None,
                "sleeve": _plan_sleeve(item, isin, cfg),
                "amount_eur": _round_eur(amount),
                "frequency": frequency,
                "monthly_eur": _round_eur(amount * per_month) if per_month is not None else None,
                "next_execution_date": item.get("next_execution_date"),
                "dynamization_rate": rate if rate else None,
                "running": not_running is None,
                "not_running_reason": not_running,
                # Trading 212 has no savings-plan endpoint: read back from the orders the plan placed.
                "inferred": bool(item.get("inferred")),
                "runs": item.get("runs") if isinstance(item.get("runs"), int) else None,
                "pie_id": item.get("pie_id"),
                "declared": bool(item.get("declared")),
            })
    return out


def trading212_fund_isins(db: Session) -> set[str]:
    """The suggested funds Trading 212 lists, so a plan could run there; empty before its list is loaded."""
    listings = Trading212Listings(db)
    return {c.isin for c in CANDIDATES if listings.listed(c.isin)}


def plans_freshness(db: Session, user_id: str) -> dict[str, Any]:
    """When the savings plans were last really fetched, and whether the latest fetch failed.

    A failed fetch keeps the old plans silently, so the page needs both facts to
    say how far to trust the list.
    """
    stamps = [load_raw(a).get("plans_synced_at") for a in _broker_depots(db, user_id)]
    stamps = [s for s in stamps if isinstance(s, str) and s]
    # Each broker's own latest sync says whether its fetch failed: a newer sync
    # at another broker must not hide it.
    failed = False
    for source in PLANS_SOURCES:
        last = (
            db.query(BrokerSyncLog)
            .filter(
                BrokerSyncLog.user_id == user_id, BrokerSyncLog.source == source,
                BrokerSyncLog.state.in_(("success", "warning")),
            )
            .order_by(BrokerSyncLog.started_at.desc())
            .first()
        )
        if last is None:
            continue
        try:
            failed = failed or bool(json.loads(last.counts_json or "{}").get("plans_unavailable"))
        except ValueError:
            pass
    return {"synced_at": min(stamps) if stamps else None, "last_fetch_failed": failed}


def _decimal_or_none(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def cash_state(db: Session, user_id: str, cfg: dict[str, Any]) -> dict[str, Any]:
    """Savings and free broker cash, and what is left above the emergency reserve.

    Counts DKB Tagesgeld, broker savings accounts (Scalable's overnight
    account) and each broker's buying power (cash not already earmarked for
    savings plans or open orders; Trading 212's free cash, which also earns
    interest there). The giro account is spending money and never
    counts. With no reserve set nothing is investable: the plan does not guess
    how much cash the owner needs.
    """
    savings = sum(
        float(a.balance or 0)
        for a in db.query(DkbAccount).filter(DkbAccount.user_id == user_id, DkbAccount.type == "tagesgeld")
    )
    broker_accounts = (
        db.query(ConnectedAccount)
        .filter(ConnectedAccount.user_id == user_id, ConnectedAccount.source.in_(BROKER_SOURCES))
        .all()
    )
    savings += sum(float(a.balance or 0) for a in broker_accounts if a.account_type == "savings")
    broker_cash: dict[str, float] = {}
    cash_accounts = {a.external_id: a for a in broker_accounts if a.account_type == "cash" and a.external_id}
    depots = [a for a in broker_accounts if a.account_type == "depot"]
    # A depot's own cash account is that depot's (its buying power already
    # covers it); the pooled fallback sums only the cash accounts no depot owns.
    owned = {f"{d.external_id}:cash" for d in depots if d.external_id}
    # Trading 212's overnight savings pot is savings, not money waiting to be
    # invested: it is shown separately and never counts as investable cash.
    owned |= {f"{d.external_id}:pot" for d in depots if d.external_id}
    pot_eur = sum(float(a.balance or 0) for a in broker_accounts if (a.external_id or "").endswith(":pot"))
    pooled_fallback: set[str] = set()
    for depot in depots:
        cash = load_raw(depot).get("cash")
        free = _decimal_or_none(cash.get("buying_power")) if isinstance(cash, dict) else None
        if free is None:
            # No buying power read yet: the depot's own cash account stands in
            # (the sync names it "<portfolio>:cash"); without one, the broker's
            # unowned cash accounts together, counted once per broker.
            own = cash_accounts.get(f"{depot.external_id}:cash") if depot.external_id else None
            if own is not None:
                free = float(own.balance or 0)
            elif depot.source not in pooled_fallback:
                pooled_fallback.add(depot.source)
                free = sum(
                    float(a.balance or 0) for a in broker_accounts
                    if a.account_type == "cash" and a.source == depot.source and a.external_id not in owned
                )
            else:
                free = 0.0
        broker_cash[depot.source] = broker_cash.get(depot.source, 0.0) + max(0.0, free)
    reserve = cfg["emergency_reserve_eur"]
    total = savings + sum(broker_cash.values())
    return {
        "savings_eur": _round_eur(savings),
        "broker_cash_eur": _round_eur(sum(broker_cash.values())),
        "broker_cash_by_broker": {k: _round_eur(v) for k, v in broker_cash.items()},
        "savings_pot_eur": _round_eur(pot_eur),
        "emergency_reserve_eur": _round_eur(reserve),
        "reserve_set": reserve > 0,
        "investable_eur": _round_eur(max(0.0, total - reserve)) if reserve > 0 else 0.0,
    }


def core_look_through(positions: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The emerging-markets share of the core, looking through the funds.

    Only funds with a known split count; a core ETF added by hand without one
    is reported as ``unknown_eur``. With no known split at all ``em_pct`` is
    None. None when the core is empty.
    """
    known = em = unknown = 0.0
    for p in positions:
        share = CORE_EM_SHARE.get(p["isin"])
        if share is None:
            unknown += p["value_eur"]
            continue
        known += p["value_eur"]
        em += p["value_eur"] * share
    if known <= 0 and unknown <= 0:
        return None
    return {
        "em_eur": _round_eur(em),
        "em_pct": round(100.0 * em / known, 1) if known > 0 else None,
        "world_em_pct": WORLD_EM_SHARE_PCT,
        "unknown_eur": _round_eur(unknown),
    }


def classify(isin: str, cfg: dict[str, Any]) -> str:
    if isin in cfg["core_isins"]:
        return "core"
    if isin in cfg["tilt_isins"]:
        return "tilt"
    return "satellite"


def _gain_share(position: dict[str, Any]) -> float:
    """The share of a position's value that is unrealised gain; unknown cost sorts last."""
    cost = position.get("cost_eur")
    if cost is None or position["value_eur"] <= 0:
        return float("inf")
    return 1.0 - cost / position["value_eur"]


def _sale_split(held: list[dict[str, Any]], amount: float) -> list[tuple[dict[str, Any], float]]:
    """Take *amount* from the positions with the least gain per euro first, larger ones on a tie.

    The same fund at DKB and at Scalable is two positions with their own FIFO
    chains (§ 20 Abs. 4 S. 7 EStG), so where to sell is a choice: the depot
    whose position carries the smallest gain per euro realises the least
    taxable gain now.
    """
    out: list[tuple[dict[str, Any], float]] = []
    left = amount
    for h in sorted(held, key=lambda p: (_gain_share(p), -p["value_eur"])):
        if left <= 0.005:
            break
        take = min(left, h["value_eur"])
        if take > 0:
            out.append((h, take))
            left -= take
    return out


def _fee_eur(fee: float) -> str:
    return eur(fee) if float(fee).is_integer() else f"{fee:.2f}".replace(".", ",") + " €"


def eur(amount: float) -> str:
    """German-style whole-euro amount ("1.000 €"), matching the frontend's de-DE formatting."""
    return f"{amount:,.0f}".replace(",", ".") + " €"


def tracking_error_label(tilt_max_pct: float) -> str:
    """Name the tracking-error budget implied by the tilt cap (report §7, Q2)."""
    if tilt_max_pct <= 15.0:
        return tr("Tight", "Eng")
    if tilt_max_pct <= 35.0:
        return tr("Moderate", "Mittel")
    return tr("Loose", "Weit")


def _round_eur(x: float) -> float:
    return round(x, 2)


def sleeve_targets_from(cfg: dict[str, Any], evidence: dict[str, Any]) -> tuple[dict[str, float], dict[str, bool]]:
    """Target percent and unlocked flag per sleeve: a sleeve without passing evidence is held at 0 %.

    The satellite's target is the capital ladder's weight (``satellite_target_pct``),
    capped by ``plan_satellite_max_pct``.
    """
    unlocked = {
        "core": True,
        "tilt": bool(evidence["tilt_unlocked"]),
        "satellite": bool(evidence["satellite_unlocked"]),
    }
    satellite = float(evidence.get("satellite_target_pct", 0.0) or 0.0)
    targets = {
        "tilt": cfg["tilt_max_pct"] if unlocked["tilt"] else 0.0,
        # ADR 0025: the ladder's weight, never above the owner's ceiling.
        "satellite": min(satellite, cfg["satellite_max_pct"]) if unlocked["satellite"] else 0.0,
    }
    targets["core"] = max(0.0, 100.0 - targets["tilt"] - targets["satellite"])
    return targets, unlocked


#: The paper sleeves' satellite budget ceiling (percent of the book).
PAPER_SATELLITE_MAX_PCT = 10.0


def satellite_picks(
    db: Session, funding: dict[str, Any] | None, target_pct: float, book_eur: float, cfg: dict[str, Any]
) -> list[dict[str, Any]]:
    """The funding candidate's paper holdings in the satellite sleeve, scaled to *target_pct*."""
    if not funding or target_pct <= 0:
        return []
    from app.foundation.models.entities import PaperHolding

    rows = (
        db.query(PaperHolding)
        .filter(PaperHolding.portfolio_id == funding["portfolio_id"], PaperHolding.quantity > 0)
        .all()
    )
    held: list[tuple[PaperHolding, float]] = []
    for h in rows:
        if classify((h.isin or "").upper(), cfg) != "satellite" or h.asset_type in ("etf", "fund", "cash"):
            continue
        held.append((h, float(h.quantity) * float(h.avg_buy_price)))
    total = sum(v for _, v in held)
    if total <= 0:
        return []
    return [
        {
            "ticker": h.ticker, "isin": h.isin, "name": h.name,
            "weight_pct": round(target_pct * v / total, 3),
            "target_eur": _round_eur(book_eur * target_pct / 100.0 * v / total),
        }
        for h, v in sorted(held, key=lambda hv: -hv[1])
    ]


def learning_line(
    db: Session, user_id: str, book_eur: float, cfg: dict[str, Any], *, today: date | None = None
) -> dict[str, Any]:
    """The learning sleeve's one line for this plan (ADR 0025 amendment 2026-11-12); amount 0 means no line.

    The pick is the largest holding of the LLM candidate's paper satellite sleeve that
    Trading 212 lists by ISIN. At stage 1 the amount is also capped by the tuition
    weight (percent of the book). The owner places the order; nothing here trades.
    """
    from app.foundation.broker_instruments import instrument_types
    from app.foundation.capital_ladder import learning_amount_eur
    from app.foundation.models.entities import LadderCandidate, PaperHolding

    info = learning_amount_eur(db, user_id, today=today)
    info["pick"] = None
    if info["amount_eur"] <= 0:
        return info
    if info["w1_pct"] is not None:
        info["amount_eur"] = round(min(info["amount_eur"], book_eur * info["w1_pct"] / 100.0), 2)
        if info["amount_eur"] <= 0:
            info["reason"] = tr("The tuition weight allows less than a cent.", "Das Lehrgeld-Gewicht erlaubt weniger als einen Cent.")
            return info
    cand = db.get(LadderCandidate, info["candidate_id"])
    rows = (
        db.query(PaperHolding)
        .filter(PaperHolding.portfolio_id == cand.portfolio_id, PaperHolding.quantity > 0)
        .all()
    ) if cand is not None else []
    held = sorted(
        ((h, str(h.isin).upper(), float(h.quantity) * float(h.avg_buy_price)) for h in rows
         if h.isin and classify(str(h.isin).upper(), cfg) == "satellite" and h.asset_type not in ("etf", "fund", "cash")),
        key=lambda hv: -hv[2],
    )
    listed = instrument_types(db, {isin for _, isin, _ in held})
    for h, isin, _ in held:
        if isin in listed:
            info["pick"] = {"ticker": h.ticker, "isin": h.isin, "name": h.name}
            return info
    info["amount_eur"] = 0.0
    info["reason"] = tr("No holding of the paper satellite sleeve is listed at Trading 212, so nothing is bought this month.",
                        "Keine Position des Papierdepots ist bei Trading 212 handelbar; diesen Monat wird nichts gekauft.")
    return info


def paper_plan_targets(db: Session) -> dict[str, Any]:
    """The plan bounds the paper sleeves' optimiser works inside (plan 2026-10-12, D5).

    The satellite budget is ``plan_satellite_max_pct`` (at most
    :data:`PAPER_SATELLITE_MAX_PCT`) even while the real satellite is locked:
    the paper experiment exists to measure Discover's picks, and it can only do
    that if it may hold some. The cap keeps the paper experiment where it was
    when ADR 0025 raised the real-book ceiling's default from 10 to 20 %. The core is held at
    its target minus the drift band at least; each satellite name at 5 % of
    the book at most. Fractions of the invested book, for
    ``foundation.quant_proposal.build_trade_proposal(config={"plan_targets": ...})``.
    """
    cfg = plan_settings(db)
    try:
        tilt_unlocked = bool(evidence_state(db)["tilt_unlocked"])
    except Exception:  # noqa: BLE001 - evidence lookup must not stop a cycle
        tilt_unlocked = False
    tilt = cfg["tilt_max_pct"] if tilt_unlocked else 0.0
    satellite = min(cfg["satellite_max_pct"], PAPER_SATELLITE_MAX_PCT)
    core_target = max(0.0, 100.0 - tilt - satellite)
    return {
        "core_min": max(0.0, core_target - cfg["drift_band_pp"]) / 100.0,
        "satellite_max": min(100.0, satellite + tilt) / 100.0,
        "name_max": 0.05,
        "core_tickers": [cfg["core_ticker"]],
        "core_isins": sorted(cfg["core_isins"]),
    }


def sleeve_plan(db: Session, user_id: str) -> dict[str, Any]:
    """The plan's sleeve targets for the rebalance view.

    Targets, unlocked flags, band, an ISIN classifier, the chosen tilt ISINs
    and ``other_budget_eur``: running savings plans into a locked sleeve (stock
    picks) are the owner's own budget and come out of the monthly contribution
    before the core is planned, exactly as in ``build_monthly_plan``.
    """
    cfg = plan_settings(db)
    targets, unlocked = sleeve_targets_from(cfg, evidence_state(db, user_id=user_id))
    other_budget = 0.0
    if cfg["contribution_mode"] != "manual_orders":
        holdings, _ = _holdings(db, user_id, cfg)
        current = {k: 0.0 for k in SLEEVES}
        for h in holdings:
            current[classify(h["isin"], cfg)] += h["value_eur"]
        split = allocate_contribution(current, targets, cfg["contribution_eur"])
        if 0 < split["satellite"] < cfg["min_order_eur"]:
            split["core"] += split["satellite"]
        locked = sum(
            p["monthly_eur"] for p in running_savings_plans(db, user_id, cfg)
            if p["running"] and p["monthly_eur"] is not None
            and p["sleeve"] in ("tilt", "satellite") and not unlocked[p["sleeve"]]
        )
        other_budget = min(locked, split["core"])
    return {
        "targets": targets,
        "unlocked": unlocked,
        "labels": dict(SLEEVE_LABELS),
        "band_pp": cfg["drift_band_pp"],
        "tilt_isins": sorted(cfg["tilt_isins"]),
        "other_budget_eur": other_budget,
        "classify": lambda isin: classify((isin or "").upper(), cfg),
    }


def _etf_suggestions(
    db: Session, holdings: list[dict[str, Any]], book: float, cfg: dict[str, Any],
) -> dict[str, Any] | None:
    """Bond, cash and gold lines from the owner's targets, plus the info-only list (D4)."""
    from app.decision.etf_suggestions import asset_class_suggestions
    from app.foundation.etf_universe import EtfUniverseProvider

    try:
        # Cached universe only: the plan page never waits on justETF.
        universe = EtfUniverseProvider().get_universe_cached()
        return asset_class_suggestions(
            get_public_settings(db), holdings, book_eur=book, universe=universe, core_isins=cfg["core_isins"],
        )
    except Exception:  # noqa: BLE001 - optional block; the plan itself must render
        logger.warning("monthly plan: ETF suggestions failed", exc_info=True)
        return None


def avoided_sales(held: float, target_pct: float, total_after: float, sold: float, unlocked: bool) -> float:
    """What a full rebalance to target would sell from a line that this plan leaves alone (F2).

    Only for unlocked lines with a target: a locked line is never sold in any plan. Under EUR 1 is noise.
    """
    if not unlocked or target_pct <= 0:
        return 0.0
    naive = max(0.0, held - target_pct / 100.0 * total_after)
    return max(0.0, naive - sold) if naive - sold >= 1.0 else 0.0


def build_monthly_plan(
    db: Session, user_id: str, *, now: datetime | None = None, lang: str = "en",
) -> dict[str, Any]:
    """Compute this month's plan for *user_id*. Read-only. *lang* ``de`` words its sentences in German."""
    with use_lang(lang):
        return _build_plan(db, user_id, now=now)


def _build_plan(db: Session, user_id: str, *, now: datetime | None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    cfg = plan_settings(db)
    evidence = evidence_state(db, now, user_id=user_id)
    holdings, synced = _holdings(db, user_id, cfg)

    current = {k: 0.0 for k in SLEEVES}
    positions: dict[str, list[dict[str, Any]]] = {k: [] for k in SLEEVES}
    for h in holdings:
        sleeve = classify(h["isin"], cfg)
        current[sleeve] += h["value_eur"]
        positions[sleeve].append(h)
    book = sum(current.values())

    targets, unlocked = sleeve_targets_from(cfg, evidence)

    contribution = cfg["contribution_eur"]
    split = allocate_contribution(current, targets, contribution)

    # A stock order below the minimum lump is not worth DKB's flat fee:
    # route that money to the core instead of placing a small order.
    if 0 < split["satellite"] < cfg["min_order_eur"]:
        split["core"] += split["satellite"]
        split["satellite"] = 0.0

    # Drift band: an unlocked sleeve far above target that contributions
    # cannot fix is sold down, and the proceeds go to the other sleeves as
    # single orders. Sales smaller than the minimum order are not worth it.
    band = cfg["drift_band_pp"]
    sales = {
        k: v for k, v in drift_sales(current, targets, unlocked, contribution, band).items()
        if v >= cfg["min_order_eur"]
    }
    reinvest = {k: 0.0 for k in SLEEVES}
    if sales:
        after_split = {k: current[k] + split[k] - sales.get(k, 0.0) for k in SLEEVES}
        reinvest_targets = {k: 0.0 if k in sales else targets[k] for k in SLEEVES}
        reinvest = allocate_contribution(after_split, reinvest_targets, sum(sales.values()))
        if 0 < reinvest["satellite"] < cfg["min_order_eur"]:
            # Too small for a stock order: keep it in the core, by selling
            # that much less of the core when the core is what is sold.
            if "core" in sales:
                sales["core"] -= reinvest["satellite"]
            else:
                reinvest["core"] += reinvest["satellite"]
            reinvest["satellite"] = 0.0

    total_after = book + contribution
    manual_mode = cfg["contribution_mode"] == "manual_orders"
    contribution_kind = "order" if manual_mode else "savings_plan"
    connected = connected_brokers(db, user_id)
    t212 = Trading212Listings(db)
    core_instrument = CORE_ETF_ISINS.get(cfg["core_isin"], tr("Passive core ETF", "Passiver Kern-ETF"))
    broker = buy_broker(cfg, connected, contribution_kind, contribution, core_instrument,
                        isin=cfg["core_isin"], t212=t212)
    broker_label = BROKER_LABELS[broker]

    # What already runs: the brokers' savings plans, per sleeve. A plan that is
    # not running (paused, or overdue) is listed but never counted.
    all_plans = running_savings_plans(db, user_id, cfg, today=now.date())
    plans = [p for p in all_plans if p["running"]]
    stopped_plans = [p for p in all_plans if not p["running"]]
    plans_by_sleeve = {k: 0.0 for k in SLEEVES}
    for plan in plans:
        if plan["monthly_eur"] is not None:
            plans_by_sleeve[plan["sleeve"]] += plan["monthly_eur"]
    plans_total = sum(plans_by_sleeve.values())
    plan_brokers = tr(" and ", " und ").join(sorted({p["broker_label"] for p in plans}))
    locked_plans = {k: plans_by_sleeve[k] for k in ("tilt", "satellite") if plans_by_sleeve[k] > 0 and not unlocked[k]}
    # Running plans into a sleeve that has no target are the owner's own budget
    # (e.g. stock picks): they are taken out of the monthly contribution and the
    # core plans only need the rest. The sleeve caps are unchanged.
    other_budget = 0.0 if manual_mode else min(sum(locked_plans.values()), split["core"])
    split["core"] = max(0.0, split["core"] - other_budget)
    split_shown = dict(split)
    if other_budget > 0:
        scale = other_budget / sum(locked_plans.values())
        for k, v in locked_plans.items():
            split_shown[k] = v * scale
    core_covered = bool(plans) and plans_by_sleeve["core"] >= split["core"] - 0.5

    statuses = {
        "core": (
            tr("Receives the monthly savings plan.", "Bekommt den monatlichen Sparplan.") if not manual_mode
            else tr("Receives this month's contribution; you place the order.",
                    "Bekommt den Sparbetrag dieses Monats; Sie geben die Order auf.")
        ),
        "tilt": evidence["tilt_reason"] or tr("Unlocked by a passing backtest.", "Durch einen bestandenen Test freigegeben."),
        "satellite": (
            evidence["satellite_reason"] if not unlocked["satellite"]
            else tr("Unlocked by a strategy that passed the evidence gate.",
                    "Durch eine Strategie freigegeben, die die Evidenzprüfung bestanden hat.")
        ),
    }
    sleeves: list[SleeveState] = []
    for k in SLEEVES:
        after = current[k] + split_shown[k] + reinvest[k] - sales.get(k, 0.0)
        status = statuses[k]
        if k != "core" and current[k] > 0 and not unlocked[k]:
            status += tr(" Existing positions stay as they are; selling would be a taxable event.",
                         " Vorhandene Positionen bleiben; ein Verkauf wäre steuerpflichtig.")
        if k in sales:
            status += tr(
                f" It is more than {band:g} points above its target and a year of contributions "
                "would not bring it back, so part of it is sold.",
                f" Er liegt mehr als {num(band, 'g')} Punkte über dem Ziel, und ein Jahr Sparbeträge gliche das "
                "nicht aus; daher wird ein Teil verkauft."
            )
        sleeves.append(SleeveState(
            key=k,
            label=tr(SLEEVE_LABELS[k], SLEEVE_LABELS_DE[k]),
            current_eur=_round_eur(current[k]),
            current_pct=round(100.0 * current[k] / book, 2) if book else 0.0,
            target_pct=round(targets[k], 2),
            max_pct=100.0 if k == "core" else (cfg["tilt_max_pct"] if k == "tilt" else cfg["satellite_max_pct"]),
            unlocked=unlocked[k],
            status=status,
            contribution_eur=_round_eur(split_shown[k]),
            after_eur=_round_eur(after),
            after_pct=round(100.0 * after / total_after, 2) if total_after else 0.0,
            positions=sorted(positions[k], key=lambda p: -p["value_eur"]),
            sale_eur=_round_eur(sales.get(k, 0.0)),
            reinvest_eur=_round_eur(reinvest[k]),
            avoided_sale_eur=_round_eur(avoided_sales(current[k], targets[k], total_after, sales.get(k, 0.0), unlocked[k])),
        ))

    satellite_broker = evidence.get("satellite_broker") or "dkb"

    def satellite_fee(amount: float) -> float:
        return order_fee_eur(satellite_broker, amount)

    def satellite_order(amount: float, source: str, kind: str = "order") -> PlanAction:
        return PlanAction(
            sleeve="satellite", kind=kind, amount_eur=_round_eur(amount),
            instrument=tr("Stock pick", "Einzelaktie"), ticker=None, isin=None,
            note=tr(
                f"{source} At {SATELLITE_BROKER_LABELS.get(satellite_broker, satellite_broker)}, as tested; the "
                f"{_fee_eur(satellite_fee(amount))} fee is {100.0 * satellite_fee(amount) / amount:.1f} % of it.",
                f"{source} Bei {SATELLITE_BROKER_LABELS.get(satellite_broker, satellite_broker)}, wie getestet; die "
                f"Gebühr von {_fee_eur(satellite_fee(amount))} sind {num(100.0 * satellite_fee(amount) / amount, '.1f')} %."
            ),
            broker=satellite_broker, broker_label=SATELLITE_BROKER_LABELS.get(satellite_broker),
        )

    def fee_at(at: str, amount: float, name: str | None = None, isin: str | None = None) -> float:
        currency = t212.currency(isin) if at == "trading212" else None
        return order_fee_eur(at, amount, name, currency=currency)

    def order_note(source: str, amount: float, at: str, name: str | None = None, isin: str | None = None) -> str:
        fee = fee_at(at, amount, name, isin)
        if fee == 0:
            return tr(f"{source} at {BROKER_LABELS[at]}, free of charge for this ETF.",
                      f"{source} bei {BROKER_LABELS[at]}, für diesen ETF kostenlos.")
        return tr(f"{source} at {BROKER_LABELS[at]}; the {_fee_eur(fee)} fee is {100.0 * fee / amount:.1f} % of it.",
                  f"{source} bei {BROKER_LABELS[at]}; die Gebühr von {_fee_eur(fee)} sind {num(100.0 * fee / amount, '.1f')} %.")

    def savings_plan_note(what: str, amount: float) -> str:
        fee = SAVINGS_PLAN_FEE_EUR[broker]
        cost = (
            tr("free of charge", "kostenlos") if fee == 0
            else tr(f"{_fee_eur(fee)} per execution ({100.0 * fee / amount:.2f} %), "
                    "nothing if it is one of DKB's promotional ETFs",
                    f"{_fee_eur(fee)} je Ausführung ({num(100.0 * fee / amount, '.2f')} %), "
                    "kostenlos bei DKB-Aktions-ETFs")
        )
        return tr(f"{what} at {broker_label}, {cost}.", f"{what} bei {broker_label}, {cost}.")

    def buy(sleeve: str, kind: str, amount: float, instrument: str, ticker: str | None,
            isin: str | None, note: str, at: str) -> PlanAction:
        return PlanAction(
            sleeve=sleeve, kind=kind, amount_eur=_round_eur(amount), instrument=instrument,
            ticker=ticker, isin=isin, note=note, broker=at, broker_label=BROKER_LABELS[at],
        )

    def order_at(amount: float, name: str | None = None, isin: str | None = None) -> str:
        return buy_broker(cfg, connected, "order", amount, name, isin=isin, t212=t212)

    def core_contribution_note(amount: float) -> str:
        if manual_mode:
            return order_note(tr("This month's contribution: one order", "Sparbetrag dieses Monats: eine Order"),
                              amount, broker, core_instrument, cfg["core_isin"])
        running = plans_by_sleeve["core"]
        if core_covered:
            return tr(f"Already covered: your savings plans at {plan_brokers} put {eur(running)} a month into the core.",
                      f"Bereits abgedeckt: Ihre Sparpläne bei {plan_brokers} legen {eur(running)} im Monat in den Kern.")
        if running > 0:
            return savings_plan_note(
                tr(f"Your core savings plans run {eur(running)} a month; raise them by {eur(amount - running)}",
                   f"Ihre Kern-Sparpläne laufen mit {eur(running)} im Monat; um {eur(amount - running)} erhöhen"),
                amount,
            )
        return savings_plan_note(tr("Your savings plan", "Ihr Sparplan"), amount)

    actions: list[PlanAction] = []
    for k in SLEEVES:
        held_at = {h.get("broker") for h in positions[k]}
        for h, amount in _sale_split(positions[k], sales.get(k, 0.0)):
            depot = h.get("broker")
            where = tr(f" at {BROKER_LABELS.get(depot, depot)}", f" bei {BROKER_LABELS.get(depot, depot)}") if depot else ""
            same_broker = {
                p.get("account_id") for p in positions[k] if p.get("broker") == depot and p["isin"] == h["isin"]
            }
            if depot and h.get("account_id") and len(same_broker) > 1:
                label = depot_label(db, depot, h["account_id"])
                where = tr(f" from your {label}", f" aus Ihrem {label}")
            per_depot = (
                tr(" The position with the smallest gain per euro is sold first; FIFO runs per depot.",
                   " Zuerst wird die Position mit dem kleinsten Gewinn je Euro verkauft; FIFO gilt je Depot.")
                if len(held_at) > 1 else ""
            )
            actions.append(PlanAction(
                sleeve=k, kind="sale", amount_eur=_round_eur(amount),
                instrument=h.get("name") or h["isin"], ticker=h.get("ticker"), isin=h["isin"] or None,
                note=tr(
                    f"Sells{where} back to the {targets[k]:g} % target. A sale realises gains: they are taxed "
                    "unless the Sparer-Pauschbetrag or an NV certificate covers them "
                    f"(Tax → Overview shows the tax-free room).{per_depot}",
                    f"Verkauft{where} zurück auf das Ziel von {num(targets[k], 'g')} %. Ein Verkauf realisiert Gewinne: "
                    "Sie werden besteuert, außer Sparer-Pauschbetrag oder NV-Bescheinigung decken sie ab "
                    f"(Steuer → Übersicht zeigt den freien Betrag).{per_depot}"
                ),
                broker=depot, broker_label=BROKER_LABELS.get(depot) if depot else None,
                account_id=h.get("account_id"),
            ))
    if split["core"] > 0:
        actions.append(buy(
            "core", contribution_kind, split["core"], core_instrument, cfg["core_ticker"], cfg["core_isin"],
            core_contribution_note(split["core"]), broker,
        ))
    if reinvest["core"] > 0:
        at = order_at(reinvest["core"], core_instrument, cfg["core_isin"])
        actions.append(buy(
            "core", "order", reinvest["core"], core_instrument, cfg["core_ticker"], cfg["core_isin"],
            order_note(tr("One order from the sale proceeds", "Eine Order aus dem Verkaufserlös"), reinvest["core"], at,
                       core_instrument, cfg["core_isin"]), at,
        ))
    if split["tilt"] > 0:
        for tilt_isin, amount in _split_tilt(positions["tilt"], cfg["tilt_isins"], split["tilt"]):
            at = order_at(amount, isin=tilt_isin) if manual_mode else broker
            actions.append(buy(
                "tilt", contribution_kind, amount, _tilt_instrument(positions["tilt"], tilt_isin), None, tilt_isin,
                order_note(tr("One order", "Eine Order"), amount, at, isin=tilt_isin) if manual_mode
                else savings_plan_note(tr("Run as a separate savings plan", "Als eigenen Sparplan führen"), amount),
                at,
            ))
    if reinvest["tilt"] > 0:
        for tilt_isin, amount in _split_tilt(positions["tilt"], cfg["tilt_isins"], reinvest["tilt"]):
            at = order_at(amount, isin=tilt_isin)
            actions.append(buy(
                "tilt", "order", amount, _tilt_instrument(positions["tilt"], tilt_isin), None, tilt_isin,
                order_note(tr("One order from the sale proceeds", "Eine Order aus dem Verkaufserlös"), amount, at,
                           isin=tilt_isin), at,
            ))
    if split["satellite"] > 0:
        actions.append(satellite_order(split["satellite"], tr("One order.", "Eine Order.")))
    if reinvest["satellite"] > 0:
        actions.append(satellite_order(reinvest["satellite"],
                                       tr("One order from the sale proceeds.", "Eine Order aus dem Verkaufserlös.")))

    # Cash above the emergency reserve: an optional one-off, split like the
    # contribution, only when one order's fee stays at or below 1 %.
    cash = cash_state(db, user_id, cfg)
    investable = cash["investable_eur"]
    one_off = {k: 0.0 for k in SLEEVES}
    notes: list[str] = []
    if investable > 0:
        at = order_at(investable, core_instrument, cfg["core_isin"])
        after_plan = {k: current[k] + split_shown[k] + reinvest[k] - sales.get(k, 0.0) for k in SLEEVES}
        planned = allocate_contribution(after_plan, targets, investable)
        if 0 < planned["satellite"] < cfg["min_order_eur"]:
            planned["core"] += planned["satellite"]
            planned["satellite"] = 0.0
        # Every order is checked against its own broker's fee: one that would
        # cost more than 1 % goes to the core order instead.
        orders: list[tuple[str, str | None, float, str]] = []  # sleeve, isin, amount, broker
        core_amount = planned["core"]
        if planned["tilt"] > 0:
            for tilt_isin, amount in _split_tilt(positions["tilt"], cfg["tilt_isins"], planned["tilt"]):
                tilt_at = order_at(amount, isin=tilt_isin)
                if fee_at(tilt_at, amount, isin=tilt_isin) <= 0.01 * amount:
                    orders.append(("tilt", tilt_isin, amount, tilt_at))
                else:
                    core_amount += amount
        if planned["satellite"] > 0:
            if satellite_fee(planned["satellite"]) <= 0.01 * planned["satellite"]:
                orders.append(("satellite", None, planned["satellite"], satellite_broker))
            else:
                core_amount += planned["satellite"]
        if core_amount > 0 and fee_at(at, core_amount, core_instrument, cfg["core_isin"]) <= 0.01 * core_amount:
            orders.insert(0, ("core", cfg["core_isin"], core_amount, at))
        if orders:
            reserve = eur(cash["emergency_reserve_eur"])
            source = tr(f"Optional one-off from cash above your {reserve} reserve: one order",
                        f"Freiwillige Einmalanlage aus Geld über Ihrer Reserve von {reserve}: eine Order")
            need: dict[str, float] = {}
            for sleeve, isin, amount, broker_at in orders:
                one_off[sleeve] += amount
                need[broker_at] = need.get(broker_at, 0.0) + amount
                if sleeve == "satellite":
                    actions.append(satellite_order(amount, tr("Optional one-off from cash.", "Freiwillige Einmalanlage aus Guthaben."),
                                                   kind="one_off"))
                elif sleeve == "core":
                    actions.append(buy(
                        "core", "one_off", amount, core_instrument, cfg["core_ticker"], isin,
                        order_note(source, amount, broker_at, core_instrument, isin), broker_at,
                    ))
                else:
                    actions.append(buy(
                        "tilt", "one_off", amount, _tilt_instrument(positions["tilt"], isin), None, isin,
                        order_note(source, amount, broker_at, isin=isin), broker_at,
                    ))
            for broker_at, amount in need.items():
                in_place = min(amount, cash["broker_cash_by_broker"].get(broker_at, 0.0))
                if amount - in_place >= 1.0:
                    account = BROKER_CASH_ACCOUNTS.get(broker_at, "cash account")
                    account_de = BROKER_CASH_ACCOUNTS_DE.get(broker_at, "Verrechnungskonto")
                    notes.append(tr(
                        f"For the one-off, move {eur(amount - in_place)} into your {account} first, from Tagesgeld "
                        f"or wherever the money sits; {eur(in_place)} is already free there.",
                        f"Für die Einmalanlage zuerst {eur(amount - in_place)} auf Ihr {account_de} überweisen, vom "
                        f"Tagesgeld oder wo das Geld liegt; {eur(in_place)} sind dort schon frei."
                    ))
        else:
            notes.append(tr(
                f"{eur(investable)} sits above your emergency reserve: too little for one order at "
                f"{BROKER_LABELS[at]} with the fee at or below 1 %, so it stays in cash for now.",
                f"{eur(investable)} liegen über Ihrer Notfallreserve: zu wenig für eine Order bei {BROKER_LABELS[at]} "
                "mit höchstens 1 % Gebühr, daher bleibt das Geld vorerst liegen."
            ))
    elif not cash["reserve_set"] and cash["savings_eur"] + cash["broker_cash_eur"] > 0:
        held = eur(cash['savings_eur'] + cash['broker_cash_eur'])
        notes.append(tr(
            f"You hold {held} in Tagesgeld and free broker cash. "
            "Set your emergency reserve under Plan settings to see how much of it could be invested.",
            f"Sie haben {held} auf Tagesgeld und als freies Guthaben beim Broker. "
            "Legen Sie in den Plan-Einstellungen Ihre Notfallreserve fest, um zu sehen, wie viel davon angelegt werden könnte."
        ))

    if plans:
        if manual_mode:
            notes.append(tr(
                f"Your savings plans at {plan_brokers} also buy {eur(plans_total)} a month on their own, "
                "on top of the orders above.",
                f"Ihre Sparpläne bei {plan_brokers} kaufen zusätzlich {eur(plans_total)} im Monat von selbst, "
                "neben den Orders oben."
            ))
        elif abs(plans_total - contribution) >= 1.0:
            notes.append(tr(
                f"Your savings plans at {plan_brokers} total {eur(plans_total)} a month, but your monthly "
                f"contribution is set to {eur(contribution)}. The plan uses the setting; change it under "
                "Plan settings if the savings plans are what you invest.",
                f"Ihre Sparpläne bei {plan_brokers} betragen zusammen {eur(plans_total)} im Monat, als Sparbetrag sind "
                f"aber {eur(contribution)} eingestellt. Der Plan rechnet mit der Einstellung; ändern Sie sie in den "
                "Plan-Einstellungen, falls die Sparpläne gelten."
            ))
        if locked_plans and other_budget > 0:
            names = ", ".join(p["name"] for p in plans if p["sleeve"] in locked_plans)
            picks = sum(locked_plans.values())
            notes.append(tr(
                f"{eur(picks)} of your {eur(contribution)} a month ({100.0 * picks / contribution:.0f} %) goes "
                f"into your own savings plans ({names}); the core gets the other {eur(split['core'])}.",
                f"{eur(picks)} Ihrer {eur(contribution)} im Monat ({100.0 * picks / contribution:.0f} %) gehen in "
                f"eigene Sparpläne ({names}); der Kern bekommt die übrigen {eur(split['core'])}."
            ))
        else:
            for k, amount in locked_plans.items():
                names = ", ".join(p["name"] for p in plans if p["sleeve"] == k)
                notes.append(tr(
                    f"{names}: {eur(amount)} a month goes into {SLEEVE_LABELS[k].lower()}, which no strategy has "
                    "unlocked yet (target 0 %). The plan would put that money into the core.",
                    f"{names}: {eur(amount)} im Monat gehen in „{SLEEVE_LABELS_DE[k]}“, was noch keine Strategie "
                    "freigegeben hat (Ziel 0 %). Der Plan würde das Geld in den Kern legen."
                ))
        for p in plans:
            if p["monthly_eur"] is None and p.get("pie_id"):
                notes.append(tr(
                    f"{p['name']} at {p['broker_label']}: its orders do not show whether this is a recurring plan, "
                    "so it is left out of the totals. If it is, set its amount under Portfolio → Accounts.",
                    f"{p['name']} bei {p['broker_label']}: An den Orders ist nicht zu erkennen, ob es ein Sparplan ist; "
                    "er zählt nicht mit. Falls doch, tragen Sie den Betrag unter Depot → Konten ein."
                ))
            elif p["monthly_eur"] is None and p["frequency"] == "UNKNOWN" and (p.get("runs") or 0) <= 1:
                notes.append(tr(
                    f"The {p['name']} savings plan at {p['broker_label']} has run once so far; its schedule "
                    "shows after the next run, until then it is left out of the totals.",
                    f"Der Sparplan {p['name']} bei {p['broker_label']} lief erst einmal; der Rhythmus zeigt sich nach "
                    "der nächsten Ausführung, bis dahin zählt er nicht mit."
                ))
            elif p["monthly_eur"] is None and p["frequency"] == "UNKNOWN":
                notes.append(tr(
                    f"The {p['name']} savings plan at {p['broker_label']} has run {p['runs']} times, but not on a "
                    "schedule the plan recognises; it is left out of the totals.",
                    f"Der Sparplan {p['name']} bei {p['broker_label']} lief {p['runs']}-mal, aber in keinem erkennbaren "
                    "Rhythmus; er zählt nicht mit."
                ))
            elif p["monthly_eur"] is None:
                notes.append(tr(
                    f"The {p['name']} savings plan runs {p['frequency'].lower()}, a schedule the plan does not "
                    "know, so it is left out of the totals.",
                    f"Der Sparplan {p['name']} hat den Rhythmus „{p['frequency'].lower()}“, den der Plan nicht kennt; "
                    "er zählt nicht mit."
                ))
    for p in stopped_plans:
        paused = p["not_running_reason"] == "paused"
        why = "is paused" if paused else f"was due on {p['next_execution_date']} and has not run"
        why_de = ("ist pausiert" if paused
                  else f"war am {day(str(p['next_execution_date']))} fällig und lief nicht")
        notes.append(tr(f"The {p['name']} savings plan {why}, so it is not counted.",
                        f"Der Sparplan {p['name']} {why_de}; er zählt nicht mit."))

    contribution_actions = [(a.sleeve, a.kind) for a in actions if a.kind != "one_off"]
    # Plans of your own that take the whole contribution leave nothing for the core to buy.
    plans_take_all = not contribution_actions and other_budget > 0 and core_covered
    only_core = contribution_actions == [("core", contribution_kind)] or plans_take_all
    locked_blocks = bool(locked_plans) and other_budget == 0
    no_change = only_core and not locked_blocks and (manual_mode or not plans or core_covered)
    picks_text = (
        f" and {eur(sum(locked_plans.values()))} into your own picks" if other_budget > 0 else ""
    )
    picks_de = f" und {eur(sum(locked_plans.values()))} in Ihre eigene Auswahl" if other_budget > 0 else ""
    idle_de = " Sonst ist diesen Monat nichts zu tun."
    sold = sum(sales.values())
    if only_core and manual_mode:
        headline = f"Buy {eur(contribution)} of {cfg['core_ticker']} at {broker_label}." + (
            f" {eur(sum(locked_plans.values()))} a month of your savings plans goes into a sleeve that is "
            "still locked." if locked_plans else " Nothing else to do this month."
        )
        headline_de = f"Kaufen Sie {cfg['core_ticker']} für {eur(contribution)} bei {broker_label}." + (
            f" {eur(sum(locked_plans.values()))} im Monat aus Ihren Sparplänen gehen in einen Teil, der noch "
            "gesperrt ist." if locked_plans else idle_de
        )
    elif only_core and plans and core_covered and not locked_blocks:
        headline = (
            f"Let your savings plans run: {eur(plans_by_sleeve['core'])} a month into the core{picks_text}. "
            "Nothing else to do this month."
        )
        headline_de = (
            f"Lassen Sie Ihre Sparpläne laufen: {eur(plans_by_sleeve['core'])} im Monat in den Kern{picks_de}."
            f"{idle_de}"
        )
    elif only_core and plans and core_covered:
        headline = (
            f"Your savings plans cover the core, and {eur(sum(locked_plans.values()))} a month of them goes "
            "into a sleeve that is still locked."
        )
        headline_de = (
            f"Ihre Sparpläne decken den Kern, und {eur(sum(locked_plans.values()))} im Monat davon gehen in "
            "einen Teil, der noch gesperrt ist."
        )
    elif only_core and plans:
        headline = (
            f"Raise your core savings plans by {eur(split['core'] - plans_by_sleeve['core'])} to "
            f"{eur(split['core'])} a month (now {eur(plans_by_sleeve['core'])})."
        )
        headline_de = (
            f"Erhöhen Sie Ihre Kern-Sparpläne um {eur(split['core'] - plans_by_sleeve['core'])} auf "
            f"{eur(split['core'])} im Monat (derzeit {eur(plans_by_sleeve['core'])})."
        )
    elif only_core:
        headline = (
            f"Let your {eur(contribution)} savings plan run into {cfg['core_ticker']}. "
            "Nothing else to do this month."
        )
        headline_de = f"Lassen Sie Ihren Sparplan über {eur(contribution)} in {cfg['core_ticker']} laufen.{idle_de}"
    elif not contribution_actions:
        headline = "No contribution is configured, so there is nothing to invest this month."
        headline_de = "Es ist kein Sparbetrag eingestellt, daher gibt es diesen Monat nichts anzulegen."
    elif sold > 0:
        headline = (
            f"Invest {eur(contribution)} and rebalance: sell {eur(sold)} and reinvest it, "
            "as listed below."
        )
        headline_de = (
            f"Legen Sie {eur(contribution)} an und gleichen Sie aus: {eur(sold)} verkaufen und neu anlegen, "
            "wie unten aufgeführt."
        )
    else:
        headline = f"Invest {eur(contribution)} as listed below."
        headline_de = f"Legen Sie {eur(contribution)} an, wie unten aufgeführt."
    one_off_total = sum(one_off.values())
    if one_off_total > 0:
        headline += f" Optionally, invest {eur(one_off_total)} of cash above your reserve."
        headline_de += f" Zusätzlich können Sie {eur(one_off_total)} Bargeld über Ihrer Reserve anlegen."

    return {
        "month": now.strftime("%Y-%m"),
        "generated_at": now.isoformat(),
        "headline": tr(headline, headline_de),
        "headline_de": headline_de,
        "no_change": no_change,
        "contribution_eur": _round_eur(contribution),
        "book_eur": _round_eur(book),
        "holdings_synced_at": synced.isoformat() if synced else None,
        "has_holdings": bool(holdings),
        "tracking_error_budget": {
            "label": tracking_error_label(cfg["tilt_max_pct"]),
            "tilt_max_pct": cfg["tilt_max_pct"],
            "satellite_max_pct": cfg["satellite_max_pct"],
        },
        "min_order_eur": cfg["min_order_eur"],
        "drift_band_pp": band,
        "contribution_mode": cfg["contribution_mode"],
        "broker": broker,
        "broker_label": broker_label,
        "broker_choice": cfg["broker"],
        "brokers_connected": connected,
        "sleeves": [asdict(s) for s in sleeves],
        "evidence": {
            "tilt": {
                "passed": bool(evidence.get("tilt_evidence_passed", unlocked["tilt"])),
                "unlocked": unlocked["tilt"],
                "reason": evidence["tilt_reason"],
            },
            "satellite": {
                "unlocked": unlocked["satellite"],
                "reason": evidence["satellite_reason"],
                "gate": evidence.get("satellite_gate"),
                "gate_reason": evidence.get("satellite_gate_reason"),
                "ladder": evidence.get("satellite_ladder"),
                "target_pct": targets["satellite"],
                "picks": satellite_picks(
                    db, evidence.get("satellite_ladder"), targets["satellite"], book + contribution, cfg
                ),
                "learning": learning_line(db, user_id, book + contribution, cfg, today=now.date()),
            },
        },
        "actions": [asdict(a) for a in actions],
        "savings_plans": {
            "items": all_plans,
            "stopped": [p for p in all_plans if not p["running"]],
            **plans_freshness(db, user_id),
            "other_budget_eur": _round_eur(other_budget),
            "other_budget_pct": round(100.0 * other_budget / contribution, 1) if contribution > 0 else 0.0,
            "core_needed_eur": _round_eur(split["core"]),
            "monthly_eur": _round_eur(plans_total),
            "by_sleeve": {k: _round_eur(v) for k, v in plans_by_sleeve.items()},
        },
        "cash": cash,
        "core_look_through": core_look_through(positions["core"]),
        "notes": notes,
        "never_sells": not sales,
        "not_investment_advice": True,
        "estimate": True,
        "not_tax_advice": True,
        "not_financial_advice": True,
        "suggested_funds": suggest_all(cfg["tilt_isins"], stored_peer_td(db), trading212_fund_isins(db)),
        "acc_dist_note": tr(ACC_DIST_NOTE, ACC_DIST_NOTE_DE),
        "mix_note": tr(MIX_NOTE, MIX_NOTE_DE),
        "etf_suggestions": _etf_suggestions(db, holdings, book, cfg),
    }
