"""AlphaCrafter API endpoints (Phase 4).

Routes:
- POST /api/alphacrafter/jobs          → start async pipeline, returns job_id
- GET  /api/alphacrafter/jobs/{id}/status → poll job status / progress
- GET  /api/alphacrafter/jobs/{id}/memory → SharedMemoryH snapshot
- GET  /api/alphacrafter/jobs/{id}/timeline → agent_history from SharedMemoryH
- POST /api/alphacrafter/recommendations/generate  → synchronous fallback
- GET  /api/alphacrafter/dossiers
- GET  /api/alphacrafter/dossiers/{id}
- GET  /api/alphacrafter/factors/library
- POST /api/alphacrafter/factors/{id}/retire
- POST /api/alphacrafter/diagnostics   → run pipeline health diagnostics
- POST /api/alphacrafter/miner/run      → legacy (synchronous)
- POST /api/alphacrafter/screener/run   → legacy
- POST /api/alphacrafter/trader/backtest → legacy
"""

import json
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session

from app.foundation.core.db import get_db
from app.foundation.models.entities import (
    AlphacrafterJobRun,
    FactorsLibrary,
    RecommendationDossier,
    User,
)
from app.foundation.auth import current_user
from app.foundation.data_backbone.bars import BarStore
from app.foundation.data_backbone.regime_store import RegimeStore
from app.foundation.providers.registry import build_provider_registry
from app.lab.alphacrafter.universe import MIN_MINER_UNIVERSE, MINER_UNIVERSE
from app.foundation.settings import get_public_settings
from app.interface.api.params import ROWS_BOUND

router = APIRouter(
    prefix="/api/alphacrafter",
    tags=["alphacrafter"],
)


def _user_scope(user_id_column, user: User):
    """Ownership filter for user-scoped rows.

    Legacy rows created before user scoping have NULL user_id; those stay
    visible to admins only.
    """
    if user.role == "admin":
        return or_(user_id_column == user.id, user_id_column.is_(None))
    return user_id_column == user.id


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class DossierResponse(BaseModel):
    """Dossier response."""
    id: UUID
    ts: datetime
    conviction: float
    dossier_json: str
    model_config = ConfigDict(from_attributes=True)


class DiagnosticStep(BaseModel):
    """A single diagnostic check result."""
    key: str
    label: str
    status: str  # "passed" | "warning" | "failed"
    message: str


class DiagnosticsResponse(BaseModel):
    """AlphaCrafter pipeline diagnostics response."""
    status: str  # "passed" | "warning" | "failed"
    summary: str
    steps: list[DiagnosticStep]
    created_at: datetime


# ---------------------------------------------------------------------------
# Async job endpoints (NEW — Phase 4 v2)
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Synchronous pipeline (legacy — kept for backward compat / cron usage)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Dossier endpoints
# ---------------------------------------------------------------------------

@router.get("/dossiers")
def list_dossiers(
    limit: int = Query(50, ge=1, le=200),
    offset: Annotated[int, Query(ge=0), ROWS_BOUND] = 0,
    symbol: str | None = Query(None),
    db: Session = Depends(get_db),
    _user: User = Depends(current_user),

) -> list[DossierResponse]:
    """List recommendation dossiers, optionally filtered by symbol."""
    stmt = select(RecommendationDossier).where(
        _user_scope(RecommendationDossier.user_id, _user)
    )
    if symbol:
        stmt = stmt.where(
            func.json_extract(RecommendationDossier.dossier_json, "$.symbol") == symbol
        )
    stmt = stmt.order_by(desc(RecommendationDossier.ts)).limit(limit).offset(offset)
    dossiers = db.execute(stmt).scalars().all()
    return [DossierResponse.model_validate(d) for d in dossiers]


# ---------------------------------------------------------------------------
# Factor library
# ---------------------------------------------------------------------------

@router.get("/factors/library")
def list_factors(
    retired: bool = Query(False),
    sort_by: str = Query("ic", pattern="^(ic|icir|name|created_at|abs_ic)$"),
    db: Session = Depends(get_db),
    _user: User = Depends(current_user),

) -> list[dict[str, Any]]:
    """List factors in the library, sorted by |ic| descending by default."""
    if retired:
        stmt = select(FactorsLibrary).where(FactorsLibrary.retired_at.isnot(None))
    else:
        stmt = select(FactorsLibrary).where(FactorsLibrary.retired_at.is_(None))

    factors = db.execute(stmt.order_by(desc(FactorsLibrary.created_at))).scalars().all()

    result = [_factor_to_dict(f) for f in factors]

    # Sort by the requested field (descending for numeric, ascending for name).
    if sort_by in ("ic", "icir", "abs_ic"):
        field = "ic" if sort_by == "abs_ic" else sort_by
        result.sort(key=lambda x: abs(x.get(field) or 0.0), reverse=True)
    elif sort_by == "name":
        result.sort(key=lambda x: (x.get("name") or "").lower())

    return result


def _factor_to_dict(f: FactorsLibrary) -> dict[str, Any]:
    """Serialise a factor row with its validation metrics for the frontend."""
    try:
        metrics = json.loads(f.ic_summary_json) if f.ic_summary_json else {}
    except (json.JSONDecodeError, TypeError):
        metrics = {}
    try:
        formula_meta = json.loads(f.formula_json) if f.formula_json else {}
    except (json.JSONDecodeError, TypeError):
        formula_meta = {}
    return {
        "id": f.id,
        "name": f.name,
        "source": f.source,
        "created_at": f.created_at,
        "retired_at": f.retired_at,
        "formula": formula_meta.get("formula"),
        "dsl": formula_meta.get("dsl"),
        "ic": metrics.get("ic"),
        "icir": metrics.get("icir"),
        "turnover": metrics.get("turnover"),
        "decay_halflife_days": metrics.get("decay_halflife_days"),
        "n_obs": metrics.get("n_obs"),
    }


@router.post("/factors/{factor_id}/retire")
def retire_factor(
    factor_id: UUID,
    db: Session = Depends(get_db),
    _user: User = Depends(current_user),

) -> dict[str, Any]:
    """Manually retire a factor."""
    factor = db.execute(
        select(FactorsLibrary).where(FactorsLibrary.id == str(factor_id))
    ).scalar()

    if not factor:
        raise HTTPException(status_code=404, detail="Factor not found")

    factor.retired_at = datetime.now(UTC)
    db.commit()

    return {"id": str(factor.id), "retired_at": factor.retired_at}


# ---------------------------------------------------------------------------
# Diagnostics endpoint
# ---------------------------------------------------------------------------

@router.post("/diagnostics")
def run_diagnostics(
    db: Session = Depends(get_db),
    _user: User = Depends(current_user),

) -> DiagnosticsResponse:
    """Run AlphaCrafter pipeline health diagnostics.

    Checks settings, price data availability, provider configuration,
    factor library state, regime data, recent pipeline runs, and dossiers.
    Returns step-by-step results following the DKB diagnostics pattern.
    """
    steps: list[DiagnosticStep] = []

    def step(key: str, label: str, status: str, message: str) -> None:
        steps.append(DiagnosticStep(key=key, label=label, status=status, message=message))

    # 1. Check index basket configuration
    settings = get_public_settings(db)
    basket_str = settings.get("alphacrafter_index_basket", "")
    symbols = [s.strip() for s in basket_str.split(",") if s.strip()] if isinstance(basket_str, str) else []
    if len(symbols) >= MIN_MINER_UNIVERSE:
        step("basket", "Index basket", "passed",
             f"{len(symbols)} symbol(s) configured: {', '.join(symbols[:8])}" +
             (f" (+{len(symbols)-8} more)" if len(symbols) > 8 else ""))
    elif symbols:
        step("basket", "Index basket", "warning",
             f"The configured basket has {len(symbols)} symbol(s), too few for a cross-sectional IC "
             f"(needs {MIN_MINER_UNIVERSE}); the miner uses the built-in {len(MINER_UNIVERSE)}-name "
             "Euro Stoxx 50 + S&P 100 universe instead. Clear the setting or list more names.")
    else:
        step("basket", "Index basket", "passed",
             f"Built-in universe: Euro Stoxx 50 + S&P 100 ({len(MINER_UNIVERSE)} names).")

    # 3. Check IC/ICIR thresholds
    min_ic = settings.get("alphacrafter_min_ic", 0.02)
    min_icir = settings.get("alphacrafter_min_icir", 0.3)
    ic_horizon = settings.get("alphacrafter_ic_horizon_days", 5)
    step("thresholds", "Factor thresholds", "passed",
         f"|IC| ≥ {min_ic}, |ICIR| ≥ {min_icir}, horizon = {ic_horizon}d")

    # 4. Check LLM proposer
    llm_propose = bool(settings.get("alphacrafter_propose_llm", False))
    if llm_propose:
        step("llm_proposer", "LLM factor proposer", "passed", "Enabled. Extra factors will be proposed by LLM.")
    else:
        step("llm_proposer", "LLM factor proposer", "warning",
             "Disabled. Only seed factors from quant_factors.py are used. "
             "Enable in Settings → Experimental → AlphaCrafter to expand the factor zoo.")

    # 5. Check price data availability
    bar_store = BarStore(db)
    try:
        symbols_with_data = bar_store.list_symbols_with_data()
    except Exception:
        symbols_with_data = []

    if symbols_with_data:
        basket_set = set(s.strip().upper() for s in (basket_str.split(",") if isinstance(basket_str, str) else []) if s.strip())
        default_set = {"EUNL.DE", "VWRL.L", "EIMI.L", "SXR8.DE"}
        target = basket_set or default_set
        covered = [s for s in symbols_with_data if s.upper() in target]
        missing = [s for s in target if s.upper() not in {d.upper() for d in symbols_with_data}]

        if not missing:
            step("price_data", "Price data", "passed",
                 f"{len(symbols_with_data)} symbol(s) with data in bar_prices. "
                 f"All {len(covered)} basket symbols covered.")
        else:
            step("price_data", "Price data", "warning",
                 f"{len(symbols_with_data)} symbol(s) with data, but missing from basket: "
                 f"{', '.join(missing)}. "
                 f"The Miner will attempt auto-download via DataIngester.")
    else:
        step("price_data", "Price data", "failed",
             "bar_prices table is empty. No price data available. "
             "The Miner will attempt auto-download on next run if a data provider is configured. "
             "Otherwise, manually load data via Market Data or DKB sync.")

    # 6. Check data providers
    try:
        registry = build_provider_registry(db)
        provider_statuses = registry.status()
        enabled = [p for p in provider_statuses if p.get("enabled")]
        available = [p for p in provider_statuses if p.get("available")]
        if available:
            names = [p.get("provider", "?") for p in available]
            step("providers", "Data providers", "passed",
                 f"{len(available)} available ({', '.join(names)}). "
                 f"{len(enabled)} enabled.")
        elif enabled:
            names = [p.get("provider", "?") for p in enabled]
            step("providers", "Data providers", "warning",
                 f"No API keys configured, but {len(enabled)} free provider(s) available ({', '.join(names)}). "
                 f"yfinance is always available as baseline.")
        else:
            step("providers", "Data providers", "warning",
                 "No providers appear to be configured. yfinance should still work as baseline.")
    except Exception as e:
        step("providers", "Data providers", "warning",
             f"Could not inspect provider registry: {e}")

    # 7. Check regime data
    regime_store = RegimeStore(db)
    try:
        snapshot = regime_store.get_latest_snapshot()
        if snapshot:
            label = snapshot.get("label", "unknown")
            ts = snapshot.get("ts")
            ts_str = ts.strftime("%Y-%m-%d %H:%M") if ts else "unknown"
            step("regime", "Regime data", "passed",
                 f"Latest snapshot: label='{label}' at {ts_str}. "
                 f"Regime-gating is active.")
        else:
            step("regime", "Regime data", "warning",
                 "No regime snapshots found. Screener will use neutral affinities "
                 "(all factors treated equally). Regime-gating will activate once "
                 "the HMM classifier runs (daily at 07:15 UTC).")
    except Exception as e:
        step("regime", "Regime data", "warning",
             f"Could not read regime snapshots: {e}")

    # 8. Check factor library
    try:
        active_count = db.execute(
            select(func.count()).select_from(FactorsLibrary).where(FactorsLibrary.retired_at.is_(None))
        ).scalar() or 0
        retired_count = db.execute(
            select(func.count()).select_from(FactorsLibrary).where(FactorsLibrary.retired_at.isnot(None))
        ).scalar() or 0
        if active_count > 0:
            # Get best IC
            best = db.execute(
                select(FactorsLibrary.ic_summary_json)
                .where(FactorsLibrary.retired_at.is_(None))
                .order_by(desc(FactorsLibrary.created_at))
                .limit(10)
            ).scalars().all()
            best_ic = 0.0
            for ic_json in best:
                try:
                    m = json.loads(ic_json) if ic_json else {}
                    ic_val = abs(m.get("ic") or 0)
                    if ic_val > best_ic:
                        best_ic = ic_val
                except (json.JSONDecodeError, TypeError):
                    pass
            step("factors", "Factor library", "passed",
                 f"{active_count} active factor(s), {retired_count} retired. "
                 f"Best |IC| in recent: {best_ic:.4f}")
        else:
            step("factors", "Factor library", "warning",
                 f"No active factors. {retired_count} retired. "
                 f"The Miner will populate this on the next pipeline run.")
    except Exception as e:
        step("factors", "Factor library", "warning",
             f"Could not inspect factor library: {e}")

    # 9. Check recent job runs
    try:
        last_job = db.execute(
            select(AlphacrafterJobRun)
            .where(_user_scope(AlphacrafterJobRun.user_id, _user))
            .order_by(desc(AlphacrafterJobRun.created_at))
            .limit(1)
        ).scalar()
        if last_job:
            status_str = last_job.status
            created = last_job.created_at.strftime("%Y-%m-%d %H:%M") if last_job.created_at else "unknown"
            completed = last_job.completed_at.strftime("%Y-%m-%d %H:%M") if last_job.completed_at else "still running"
            result_msg = ""
            if last_job.result_json:
                try:
                    r = json.loads(last_job.result_json)
                    result_msg = f" — {r.get('message', '')}"
                except (json.JSONDecodeError, TypeError):
                    pass
            error_msg = f" — Error: {last_job.error_message}" if last_job.error_message else ""
            step("last_job", "Last pipeline run", "passed" if status_str == "completed" else "warning",
                 f"Status: {status_str}. Started: {created}, finished: {completed}.{result_msg}{error_msg}")
        else:
            step("last_job", "Last pipeline run", "warning",
                 "No pipeline runs found. Click 'Generate Recommendations' to run the first pipeline.")
    except Exception as e:
        step("last_job", "Last pipeline run", "warning",
             f"Could not inspect job history: {e}")

    # 10. Check dossiers
    try:
        dossier_count = db.execute(
            select(func.count())
            .select_from(RecommendationDossier)
            .where(_user_scope(RecommendationDossier.user_id, _user))
        ).scalar() or 0
        if dossier_count > 0:
            latest = db.execute(
                select(RecommendationDossier.ts, RecommendationDossier.conviction)
                .where(_user_scope(RecommendationDossier.user_id, _user))
                .order_by(desc(RecommendationDossier.ts))
                .limit(1)
            ).first()
            ts_str = latest[0].strftime("%Y-%m-%d %H:%M") if latest and latest[0] else "unknown"
            conv_val = latest[1] if latest and latest[1] is not None else 0.0
            step("dossiers", "Recommendation dossiers", "passed",
                 f"{dossier_count} dossier(s) total. Latest: {ts_str} (conviction: {conv_val:.0%}).")
        else:
            step("dossiers", "Recommendation dossiers", "warning",
                 "No dossiers yet. Run the pipeline to generate recommendations.")
    except Exception as e:
        step("dossiers", "Recommendation dossiers", "warning",
             f"Could not inspect dossiers: {e}")

    # Compute overall status
    statuses = [s.status for s in steps]
    if "failed" in statuses:
        overall = "failed"
    elif "warning" in statuses:
        overall = "warning"
    else:
        overall = "passed"

    # Build summary
    failed = [s for s in steps if s.status == "failed"]
    warnings = [s for s in steps if s.status == "warning"]
    if failed:
        summary = f"{len(failed)} blocking issue(s), {len(warnings)} warning(s). Pipeline may not produce output."
    elif warnings:
        summary = f"{len(warnings)} warning(s). Pipeline should work but with reduced functionality."
    else:
        summary = "All checks passed. Pipeline should produce dossiers."

    return DiagnosticsResponse(
        status=overall,
        summary=summary,
        steps=steps,
        created_at=datetime.now(UTC),
    )


# ---------------------------------------------------------------------------
# Legacy standalone stage endpoints (kept for debugging)
# ---------------------------------------------------------------------------

