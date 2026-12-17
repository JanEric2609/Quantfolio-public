"""The algo overview: read-only, signed-in users only, nothing funded (ADR 0029)."""
from fastapi.testclient import TestClient

from app.lab.algo_lab import cards


def test_cards_respect_the_family_cap_and_are_all_risk_overlays():
    assert len(cards.CARDS) <= cards.MAX_ARMS
    assert {c["verdict_class"] for c in cards.CARDS} == {"risk overlay"}
    assert len({c["id"] for c in cards.CARDS}) == len(cards.CARDS)


def test_overview_needs_a_session_and_funds_nothing():
    from app.main import app

    client = TestClient(app)
    assert client.get("/api/algo/overview").status_code in (401, 403)
    assert not [r for r in app.routes if getattr(r, "path", "").startswith("/api/algo")
                and (getattr(r, "methods", set()) - {"GET", "HEAD"})]


def test_overview_payload(monkeypatch):
    from app.foundation.auth import current_user
    from app.main import app

    app.dependency_overrides[current_user] = lambda: object()
    try:
        body = TestClient(app).get("/api/algo/overview").json()
    finally:
        app.dependency_overrides.pop(current_user, None)
    assert body["paper_only"] is True and body["funded_candidates"] == 0
    assert body["years_to_detect"][0]["sharpe"] == 0.5 and body["years_to_detect"][0]["years"] > 20
    assert any("#0005" in n["quantpedia"] for n in body["not_carded"])
    assert body["paper_cells"][0]["id"] == "trend100_state"


def test_paper_cells_are_declared_and_unfunded():
    ids = {c["id"] for c in cards.PAPER_CELLS}
    assert "trend100_state" in ids
    assert all(c["status"].startswith(("replay", "draft", "running")) for c in cards.PAPER_CELLS)


# --- A6: pooled e-BH and shrinkage -------------------------------------------------

def test_pooled_e_bh_counts_every_family_in_k():
    from app.lab.algo_lab import pooled_e_bh

    out = pooled_e_bh({"a": {"x": 5000.0, "y": 1.0}, "b": {"z": 2.0, "w": float("nan")}}, alpha=0.01)
    assert out["k"] == 4
    assert out["rejected"] == 1  # K/(alpha*1) = 400 <= 5000; rank 2 needs 200
    top = out["rows"][0]
    assert top["key"] == "a/x" and top["rejected"] and top["needed"] == 400.0
    assert [r["e_value"] for r in out["rows"]][-1] == 1.0  # NaN counted as no evidence
    assert pooled_e_bh({})["k"] == 0 and pooled_e_bh({})["rejected"] == 0


def test_pooled_k_makes_a_marginal_signal_fail():
    from app.lab.algo_lab import pooled_e_bh

    alone = pooled_e_bh({"a": {"x": 150.0}}, alpha=0.01)
    pooled = pooled_e_bh({"a": {"x": 150.0}, "b": {f"n{i}": 1.0 for i in range(5)}}, alpha=0.01)
    assert alone["rejected"] == 1 and pooled["rejected"] == 0


def test_shrinkage_pulls_toward_the_mean_and_needs_four():
    from app.lab.algo_lab import shrinkage_diagnostic

    assert shrinkage_diagnostic([1.0, 2.0, 3.0], [1.0, 1.0, 1.0]) is None
    assert shrinkage_diagnostic([1.0] * 4, [1.0] * 3) is None
    out = shrinkage_diagnostic([0.0, 1.0, 2.0, 7.0], [1.0] * 4)
    assert 0.0 < out["factor"] < 1.0
    assert out["shrunk"][3] < 7.0 and out["shrunk"][0] > 0.0
    flat = shrinkage_diagnostic([1.0] * 4, [1.0] * 4)
    assert flat["factor"] == 0.0 and flat["shrunk"] == [1.0] * 4
    noisy = shrinkage_diagnostic([0.0, 0.1, 0.2, 0.3], [5.0] * 4)
    assert noisy["factor"] == 0.0


def test_pooled_evidence_endpoint(monkeypatch):
    from datetime import UTC, date, datetime

    from app.foundation.auth import current_user
    from app.foundation.core.db import get_db
    from app.foundation.models.entities import LadderCandidate, LadderEvidenceDaily
    from app.interface.api import algo as algo_api
    from app.main import app
    from tests.test_capital_ladder import _memory_db  # noqa: PLC0415

    db = _memory_db()
    cand = LadderCandidate(user_id="u1", slot="llm", kind="advisor", ref_id="r", portfolio_id="p",
                           config_hash="h", epoch=2, pi=0.5, born_at=datetime.now(UTC))
    db.add(cand)
    db.flush()
    db.add_all([LadderEvidenceDaily(candidate_id=cand.id, day=date(2026, 12, d), e_skill=float(d)) for d in (1, 2)])
    db.add(LadderCandidate(user_id="u1", slot="rules", kind="paper", ref_id="r2", portfolio_id="p2",
                           config_hash="h2", epoch=1, pi=0.5, born_at=datetime.now(UTC)))
    db.commit()
    sig = [{"label": f"s{i}", "days": 30, "e_skill": 1.0 + i, "mean_daily": 0.001 * i, "ci90_daily": [0.001 * i - 0.002, 0.001 * i + 0.002]}
           for i in range(5)]
    sig.append({"label": "empty", "days": 0, "e_skill": 1.0})
    sig.append({"label": "noci", "days": 5, "e_skill": 1.0, "mean_daily": None, "ci90_daily": None})
    monkeypatch.setattr(algo_api, "forward_lab_summary", lambda _db: {"signals": sig})

    class _U:
        id = "u1"

    app.dependency_overrides[current_user] = lambda: _U()
    app.dependency_overrides[get_db] = lambda: db
    try:
        body = TestClient(app).get("/api/algo/pooled-evidence").json()
    finally:
        app.dependency_overrides.clear()
    assert body["k"] == 9  # all 7 signals (not-started ones count in K) + 2 live ladder candidates
    ladder = {r["name"]: r["e_value"] for r in body["rows"] if r["family"] == "ladder"}
    assert ladder == {"llm (epoch 2)": 2.0, "rules (epoch 1)": 1.0}
    assert body["shrinkage"]["k"] == 5 and len(body["shrinkage"]["rows"]) == 5
