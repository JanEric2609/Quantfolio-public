"""Family mode: extra accounts with a simple interface, kept apart from the owner's data.

The owner (role ``admin``) creates family accounts (role ``family``). A family
account has its own portfolio, watchlist and preferences (every table is keyed
by ``user_id``) and can reach only the endpoints in ``FAMILY_ALLOWED``. The list
is fail-closed: a new endpoint is invisible to family accounts until it is added
here, so the owner's brokers, desk, settings and research never open up by accident.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.foundation import auth_sessions
from app.foundation.core.security import hash_password, name_key
from app.foundation.models.entities import PasskeyCredential, Portfolio, User, UserPreference

FAMILY_ROLE = "family"
LANGUAGES = ("de", "en")
UI_MODES = ("simple", "full")
#: How much the person knows about investing; sets how deep explanations go (never hides a section).
LEVELS = ("beginner", "informed", "expert")

#: Banks and brokers a person can say they use (a choice only; nothing is connected by it).
BROKERS = ("dkb", "other")

#: Sections a family user can switch on or off, in display order. ``overview`` is always on.
SECTIONS = ("overview", "holdings", "dividends", "spending", "performance", "activity", "tax", "news", "ideas", "watchlist", "risk", "goal", "analysis", "learn")
DEFAULT_SECTIONS = ("overview", "holdings", "dividends", "spending", "performance", "activity", "tax", "news", "risk", "analysis", "learn")

#: (method set, path regex) pairs a family account may call. Everything else is a 403.
_P = r"^/api/portfolio"
_B = r"^/api/budget"
FAMILY_ALLOWED: tuple[tuple[frozenset[str], re.Pattern[str]], ...] = tuple(
    (frozenset(methods), re.compile(pattern))
    for methods, pattern in (
        (("GET", "POST"), r"^/api/auth/(me|logout|status)$"),
        # Own sign-ins only.
        (("GET",), r"^/api/auth/sessions$"),
        # Public anyway: someone signed in here may open an invite for another person.
        (("POST",), r"^/api/auth/invite/(check|accept)$"),
        (("POST",), r"^/api/auth/sessions/end-all$"),
        (("PUT",), r"^/api/me/preferences$"),
        # Retirement check: own inputs and own book only.
        (("GET", "PUT"), r"^/api/me/retirement$"),
        # Passkeys: every handler is scoped to the caller's own credentials.
        (("POST",), r"^/api/auth/passkey/register/(options|verify)$"),
        (("GET",), r"^/api/auth/passkey/credentials$"),
        (("DELETE",), r"^/api/auth/passkey/credentials/[^/]+$"),
        (("GET",), r"^/api/me$"),
        # Own data as a download: every table is filtered on the caller.
        (("GET",), r"^/api/me/export$"),
        (("GET",), r"^/api/me/tax-estimate$"),
        (("GET",), r"^/api/me/(news|ideas)$"),
        # Own DKB link: every handler is scoped to the caller (own login row,
        # own sync sessions); the owner's login is never reachable from here.
        (("GET", "PUT", "DELETE"), r"^/api/me/dkb$"),
        (("POST",), r"^/api/me/dkb/sync$"),
        (("GET",), r"^/api/me/dkb/sync/status$"),
        (("GET", "POST"), _P + r"/holdings$"),
        (("PUT", "DELETE"), _P + r"/holdings/[^/]+$"),
        (("GET",), _P + r"/(performance|wealth|dividends|activity|allocation|snapshots|benchmarks)$"),
        # Handlers read only the caller's own book (user_id is passed down).
        (("GET",), _P + r"/(xray|stress|stress/replay|stress/tail|stress/factors)$"),
        # Own target mix: both handlers filter on the caller's user_id.
        (("GET", "PUT"), _P + r"/target-allocation$"),
        # Spending (the budget pages): every handler reads and writes the caller's own rows.
        (("GET", "POST"), _B + r"/(expenses|subscriptions|income-sources|invoices|categories|rules)$"),
        (("PUT", "DELETE"), _B + r"/(expenses|subscriptions|income-sources|invoices|categories)/[^/]+$"),
        (("DELETE",), _B + r"/rules/[^/]+$"),
        (("GET",), _B + r"/(summary|subscriptions/suggestions|envelopes|envelopes/history|buffer|reports/sankey|review)$"),
        (("PUT",), _B + r"/envelopes/[^/]+$"),
        (("POST",), _B + r"/(envelopes/cover|categorize/run)$"),
        (("POST",), _B + r"/subscriptions/[^/]+/mark-paid$"),
        (("POST",), _B + r"/invoices/[^/]+/(mark-paid|mark-unpaid)$"),
        # Analysis section: each handler computes from the caller's own positions
        # (user_id is passed down). Nothing that reads the owner's plan or books.
        (("GET",), r"^/api/quant/portfolio/(risk|projection|optimization|allocator)$"),
        (("GET",), r"^/api/quant/portfolio/projection/long-history$"),
        (("GET",), r"^/api/quant/correlation-matrix$"),
        (("GET",), r"^/api/quant/goals$"),
        # Quant Lab tools. A member's backtest runs are counted apart from the owner's trials.
        (("GET",), r"^/api/quant/backtest/strategies$"),
        (("POST",), r"^/api/quant/backtest/run$"),
        # The book views and the analysis: every handler filters on the caller's user_id.
        (("GET",), r"^/api/quant/portfolio/summary$"),
        (("GET",), r"^/api/quant/portfolio/real/(holdings|performance|summary|risk)$"),
        (("GET",), r"^/api/quant/correlation/rolling$"),
        (("GET",), r"^/api/quant/factors/(attribution|dashboard|rotation|smart-beta)$"),
        (("POST",), r"^/api/attribution/(brinson|factor)$"),
        (("GET",), r"^/api/attribution/runs(/[^/]+)?$"),
        (("GET",), r"^/api/quant/runs/recent$"),
        (("GET", "POST"), r"^/api/quant/(experiments|graveyard)$"),
        (("POST",), r"^/api/quant/experiments/[^/]+/run$"),
        (("GET",), r"^/api/quant/experiments/[^/]+/runs$"),
        # News, analyst views and macro figures: public market data.
        (("GET",), r"^/api/quant/market/(macro|sentiment/[^/]+|analyst/[^/]+)$"),
        # Market state: general market data, nothing of anyone's book.
        (("GET",), r"^/api/quant/regime/factor-weights$"),
        (("GET",), r"^/api/data/regime/history$"),
        (("GET",), r"^/api/market/ciss$"),
        # Public instrument names, ISINs and symbols only; nothing of the owner's book.
        (("GET",), _P + r"/instrument-search$"),
        (("GET", "POST"), _P + r"/watchlist$"),
        (("DELETE",), _P + r"/watchlist/[^/]+$"),
        (("GET",), r"^/api/market/(quote|history)/[^/]+$"),
        # A crash in the family pages reaches the owner's error list like any other (write only).
        (("POST",), r"^/api/errors/client$"),
    )
)


#: Calculations that keep a server thread busy, so one family account cannot slow everyone down.
#: The buttons get a tight limit; the reads are loose, since one page opens several at once.
_HEAVY_RUNS = re.compile(r"^/api/(me/retirement|budget/categorize/run|quant/backtest/run|quant/experiments/[^/]+/run|attribution/(brinson|factor))$")
_HEAVY_READS = re.compile(
    r"^/api/(me/retirement|portfolio/stress(/[^/]+)?|quant/portfolio/(optimization|allocator|projection(/long-history)?|risk|real/risk)"
    r"|quant/factors/[^/]+|quant/correlation-matrix|quant/correlation/rolling)$"
)


#: A cache miss goes to a price provider. The home page asks once per holding, so this one is wider.
_HEAVY_HISTORY = re.compile(r"^/api/market/history/[^/]+$")


def heavy_limit(method: str, path: str) -> str | None:
    """The rate limit of one family account for this request, or None."""
    if method.upper() in ("POST", "PUT") and _HEAVY_RUNS.match(path):
        return "10/minute"
    if method.upper() == "GET" and _HEAVY_READS.match(path):
        return "60/minute"
    if method.upper() == "GET" and _HEAVY_HISTORY.match(path):
        return "120/minute"
    return None


def is_allowed(method: str, path: str) -> bool:
    return any(method.upper() in methods and rx.fullmatch(path) for methods, rx in FAMILY_ALLOWED)


def default_preferences(user: User) -> dict:
    family = user.role == FAMILY_ROLE
    return {
        "language": "en",
        # False until the person (or their invite) chose one; the browser's own choice stands until then.
        "language_set": False,
        "ui_mode": "simple" if family else "full",
        "sections": list(DEFAULT_SECTIONS) if family else list(SECTIONS),
        "knowledge_level": "beginner" if family else "expert",
        "brokers": [],
        "onboarded": not family,
    }


def get_preferences(db: Session, user: User) -> dict:
    out = default_preferences(user)
    row = db.get(UserPreference, user.id)
    if row is None:
        return out
    out["language_set"] = row.language in LANGUAGES
    out["language"] = row.language if out["language_set"] else out["language"]
    out["ui_mode"] = row.ui_mode if row.ui_mode in UI_MODES else out["ui_mode"]
    out["knowledge_level"] = row.knowledge_level if row.knowledge_level in LEVELS else out["knowledge_level"]
    if row.brokers_json:
        try:
            out["brokers"] = _clean_brokers(json.loads(row.brokers_json))
        except ValueError:
            pass
    if row.sections_json:
        try:
            out["sections"] = _clean_sections(json.loads(row.sections_json))
        except ValueError:
            pass
    out["onboarded"] = row.onboarded_at is not None or user.role != FAMILY_ROLE
    return out


def _clean_sections(raw: object) -> list[str]:
    wanted = {s for s in raw if isinstance(s, str)} if isinstance(raw, list) else set()
    wanted.add("overview")
    return [s for s in SECTIONS if s in wanted]


def _clean_brokers(raw: object) -> list[str]:
    wanted = {s for s in raw if isinstance(s, str)} if isinstance(raw, list) else set()
    return [b for b in BROKERS if b in wanted]


def save_preferences(
    db: Session,
    user: User,
    *,
    language: str | None = None,
    ui_mode: str | None = None,
    sections: list[str] | None = None,
    knowledge_level: str | None = None,
    brokers: list[str] | None = None,
    onboarded: bool | None = None,
) -> dict:
    if language is not None and language not in LANGUAGES:
        raise HTTPException(status_code=422, detail="Unknown language")
    if ui_mode is not None and ui_mode not in UI_MODES:
        raise HTTPException(status_code=422, detail="Unknown interface mode")
    if knowledge_level is not None and knowledge_level not in LEVELS:
        raise HTTPException(status_code=422, detail="Unknown knowledge level")
    if user.role == FAMILY_ROLE and ui_mode == "full":
        raise HTTPException(status_code=403, detail="Family accounts use the simple interface")
    row = db.get(UserPreference, user.id)
    if row is None:
        current = default_preferences(user)
        # An empty language means "not chosen": saving another preference must not fix the screen to English.
        row = UserPreference(user_id=user.id, language="", ui_mode=current["ui_mode"], sections_json=None)
        db.add(row)
    if language is not None:
        row.language = language
    if ui_mode is not None:
        row.ui_mode = ui_mode
    if knowledge_level is not None:
        row.knowledge_level = knowledge_level
    if brokers is not None:
        row.brokers_json = json.dumps(_clean_brokers(brokers))
    if sections is not None:
        row.sections_json = json.dumps(_clean_sections(sections))
    if onboarded:
        row.onboarded_at = row.onboarded_at or datetime.now(timezone.utc)
    db.commit()
    return get_preferences(db, user)


def create_family_user(db: Session, username: str, password: str, language: str = "de") -> User:
    if language not in LANGUAGES:
        raise HTTPException(status_code=422, detail="Unknown language")
    username = username.strip()
    if len(username) < 2:
        raise HTTPException(status_code=422, detail="Username is too short")
    # Sign-in ignores capitals, so "Mama" and "mama" cannot be two people.
    if any(name_key(taken) == name_key(username) for (taken,) in db.query(User.username).all()):
        raise HTTPException(status_code=409, detail="Username already taken")
    user = User(username=username, password_hash=hash_password(password), role=FAMILY_ROLE)
    db.add(user)
    db.flush()
    db.add(Portfolio(user_id=user.id, name="Main Portfolio", currency="EUR"))
    db.add(UserPreference(user_id=user.id, language=language, ui_mode="simple"))
    db.commit()
    return user


def full_app_users(db: Session) -> list[User]:
    """Everyone but the family members: who the research and decision jobs run for.

    A member sees none of what those jobs make (Discover runs, paper books, plans, model reviews), and each one
    costs hours of the local model, so a run per member would only delay the owner's.
    """
    return db.query(User).filter(User.role != FAMILY_ROLE).order_by(User.created_at).all()


def family_users(db: Session) -> list[User]:
    return db.query(User).filter(User.role == FAMILY_ROLE).order_by(User.created_at).all()


def reset_family_password(db: Session, user_id: str, password: str) -> None:
    user = _family_user(db, user_id)
    user.password_hash = hash_password(password)
    user.session_version = (user.session_version or 0) + 1
    # A reset is the owner's recovery step for a lost or shared device: passkeys
    # would otherwise keep signing in, so the person registers them again.
    db.query(PasskeyCredential).filter(PasskeyCredential.user_id == user.id).delete(synchronize_session=False)
    auth_sessions.end_all(db, user.id)  # or the dead sign-ins stay in the device list
    db.commit()


def delete_family_user(db: Session, user_id: str) -> None:
    user = _family_user(db, user_id)
    db.delete(user)
    db.commit()


def _family_user(db: Session, user_id: str) -> User:
    user = db.get(User, user_id)
    if user is None or user.role != FAMILY_ROLE:
        raise HTTPException(status_code=404, detail="Family account not found")
    return user
