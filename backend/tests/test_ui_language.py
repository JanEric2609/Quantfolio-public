"""Sentences the server writes follow the reader's language on reads, and stay English otherwise."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.decision.verification import trust
from app.foundation import allocation, tax_allowances
from app.foundation.lang import tr, use_lang
from app.interface.middleware import RequestLanguage


def _client() -> TestClient:
    app = FastAPI()

    @app.api_route("/say", methods=["GET", "POST"])
    def say() -> str:
        return tr("Good day", "Guten Tag")

    app.add_middleware(RequestLanguage)
    return TestClient(app)


def test_a_read_is_answered_in_the_screen_language() -> None:
    client = _client()
    assert client.get("/say", headers={"X-UI-Language": "de"}).json() == "Guten Tag"
    assert client.get("/say").json() == "Good day"


def test_a_write_stays_english_so_stored_text_does() -> None:
    assert _client().post("/say", headers={"X-UI-Language": "de"}).json() == "Good day"


def test_german_sentences_keep_their_figures() -> None:
    sel = {"series": "selection_w", "n_fallback_days": 0}
    grid = {"time_to_know": {"grid": [{"edge_21d": 0.005, "q50_years": 6.25}, {"edge_21d": 0.0025, "beyond_40y": True}]}}
    with use_lang("de"):
        assert trust._days(1) == "1 Handelstag"
        assert trust._days(1200) == "1.200 Handelstage"
        assert "gleicher Sektor" in trust._selection_scope(sel)
        assert "etwa 6,2 Jahre" in trust._grid_phrase(grid) or "etwa 6,3 Jahre" in trust._grid_phrase(grid)
        assert "> 40 Jahre" in trust._grid_phrase(grid)
        assert tax_allowances._how_to("dkb")["nv"].startswith("Die NV-Bescheinigung")
    assert tax_allowances._how_to("dkb")["nv"].startswith("Upload")
    assert set(allocation.METHOD_LABELS_DE) == set(allocation.METHOD_LABELS)
