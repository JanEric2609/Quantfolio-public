"""FinAgent API endpoints: Budget, Substitution, Explainer agents + RAG + LLM health."""

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.interface.api.params import MonthField, YearField
from app.foundation.core.db import get_db
from app.foundation.models.entities import User
from app.foundation.auth import current_user
from app.foundation.llm.scheduler import get_scheduler
from app.foundation.schemas.bounds import MoneyFloat

router = APIRouter(prefix="/api/finagent", tags=["finagent"])


class BudgetQueryRequest(BaseModel):
    query: str
    year: YearField
    month: MonthField


class SubstitutionRequest(BaseModel):
    category: str
    current_spend: float


class ExplainerRequest(BaseModel):
    amount: MoneyFloat
    category: str
    description: str
    date: str
    historical_avg: float | None = None


class RAGRetrieveRequest(BaseModel):
    query: str
    top_k: int = 3
    item_type_filter: str | None = None


class LLMHealthResponse(BaseModel):
    local_llama_up: bool
    anthropic_reachable: bool
    openai_reachable: bool
    last_check: str


class QueueStatusResponse(BaseModel):
    pending_interactive: int
    pending_batch_research: int
    pending_routine: int
    in_flight: int
    completed: int


_EMBED_MAX_TEXTS = 100
_EMBED_MAX_TEXT_LEN = 4_000  # chars per item


@router.get("/llm/queue", response_model=QueueStatusResponse)
def llm_queue_status(user: User = Depends(current_user)) -> QueueStatusResponse:
    """Get current LLM task queue status and depth."""
    scheduler = get_scheduler()
    status = scheduler.queue_status()

    return QueueStatusResponse(
        pending_interactive=status["pending_interactive"],
        pending_batch_research=status["pending_batch_research"],
        pending_routine=status["pending_routine"],
        in_flight=status["in_flight"],
        completed=status["completed"],
    )


@router.get("/llm/health", response_model=LLMHealthResponse)
async def llm_health(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> LLMHealthResponse:
    """Check health of all LLM backends (local, Anthropic, OpenAI)."""
    from app.foundation.llm.router import RouterConfig
    from app.foundation.settings import probe_root
    from datetime import UTC, datetime

    config = RouterConfig(db)

    # Check local llama.cpp
    local_up = False
    try:
        import httpx

        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"{probe_root(config.llm_base_url)}/health")
            local_up = resp.status_code == 200
    except Exception:
        pass

    # Check Anthropic (just verify key presence; full check would need API call)
    anthropic_reachable = config.anthropic_key is not None

    # Check OpenAI
    openai_reachable = config.openai_key is not None

    return LLMHealthResponse(
        local_llama_up=local_up,
        anthropic_reachable=anthropic_reachable,
        openai_reachable=openai_reachable,
        last_check=datetime.now(UTC).isoformat(),
    )


@router.get("/llm/routing")
def llm_routing_info(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Get routing decision info: which backend gets which task type."""
    from app.foundation.llm.router import RouterConfig

    config = RouterConfig(db)
    scheduler = get_scheduler()

    routing = {
        "interactive": "local",  # interactive always routes local per L24
        "batch_research": "anthropic" if config.anthropic_key else ("openai" if config.openai_key else "local_degraded"),
        "routine": "local",
        "queue_status": scheduler.queue_status(),
    }

    return routing
