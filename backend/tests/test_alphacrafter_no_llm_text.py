"""N4: text an LLM writes must not move a factor's screening score."""

import json

from app.foundation.models.entities import FactorsLibrary
from app.lab.alphacrafter import screener


def _factor(name: str, source: str, formula: str = "rank(close)") -> FactorsLibrary:
    return FactorsLibrary(
        name=name,
        formula_json=json.dumps({"formula": formula, "dsl": formula, "name": name}),
        source=source,
        ic_summary_json=json.dumps({"ic": 0.05, "icir": 1.0, "ic_series": [0.05] * 10}),
    )


def _score(factor: FactorsLibrary, regime: str | None = "bull", crisis: bool = False) -> float:
    return screener._score_candidate(factor, regime, crisis).score


def test_an_llm_name_cannot_earn_a_regime_multiplier():
    plain = _factor("x1", "llm")
    flattering = _factor("great_momentum_alpha_trend", "llm")
    assert _score(plain) == _score(flattering)
    assert screener._score_candidate(flattering, "bull", False).category == "unknown"


def test_the_formula_still_classifies_an_llm_factor():
    # The validated formula is what the factor computes, so it may set the category.
    scored = screener._score_candidate(_factor("x1", "llm", "rank(vol_20)"), "bear", False)
    assert scored.category == "low_vol"


def test_seed_factors_keep_their_names_as_category():
    scored = screener._score_candidate(_factor("momentum_12_1", "seed"), "bull", False)
    assert scored.category == "momentum"
    assert scored.score > _score(_factor("x1", "seed"))
