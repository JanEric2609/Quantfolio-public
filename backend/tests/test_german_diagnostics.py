"""The advisor diagnostics, the ladder's next step and the Learn tax note read in German.

Every scenario in ``test_advisor_diagnostics`` runs once more with a German
reader: the English report is what that test asserts on, the German one is
checked here for sentences that were left in English.
"""
import inspect
import re

import pytest
import test_advisor_diagnostics as scenarios

from app.decision.graduation import ladder as lad
from app.foundation.lang import use_lang
from app.interface.api.learn import sale_tax

# Words that only an English sentence would contain.
ENGLISH = re.compile(r"\b(the|and|is|are|was|of|to|with|this|has|have|needs?|not|no)\b")
# Quoted codes, stored error texts and server messages stay as they are written.
QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"|`[^`]*`|'\{[^}]*\}'")

SCENARIOS = sorted(n for n, f in vars(scenarios).items() if n.startswith("test_") and callable(f))


def _leftover(text: str | None) -> str | None:
    if not text:
        return None
    bare = QUOTED.sub("", text.split("Letzter Fehler:")[0].split("häufigster Grund:")[0])
    return text if ENGLISH.search(bare) else None


@pytest.mark.parametrize("name", SCENARIOS)
def test_report_is_german_for_a_german_reader(name, monkeypatch) -> None:
    real = scenarios.run_advisor_diagnostics
    reports: list[tuple[dict, dict]] = []

    def both(db, user_id, **kwargs):
        english = real(db, user_id, **kwargs)
        with use_lang("de"):
            reports.append((english, real(db, user_id, **kwargs)))
        return english

    monkeypatch.setattr(scenarios, "run_advisor_diagnostics", both)
    test = getattr(scenarios, name)
    if "monkeypatch" in inspect.signature(test).parameters:
        test(monkeypatch)
    else:
        test()

    for english, german in reports:
        assert german["status"] == english["status"]
        assert german["summary"] != english["summary"]
        assert _leftover(german["summary"]) is None
        for en, de in zip(english["checks"], german["checks"], strict=True):
            assert de["status"] == en["status"]
            assert de["label"] != en["label"]
            for field in ("detail", "remedy"):
                if en[field]:
                    assert de[field] != en[field], de[field]
                    assert _leftover(de[field]) is None


def _inputs(**kw) -> lad.StageInputs:
    base = dict(days=200, e_skill=1.5, e_harm=1.0, cum_x=0.0, rel_dd=0.0, dd_band=None,
                null_band=None, brier=None, vetoed=False, earned_at=20.0, proven_at=100.0)
    base.update(kw)
    return lad.StageInputs(**base)


@pytest.mark.parametrize(("stage", "kw"), [
    (0, {"days": 1}),
    (0, {"vetoed": True}),
    (0, {"e_harm": 1000.0}),
    (0, {"null_band": 0.01, "cum_x": -0.5}),
    (0, {"brier": 0.9}),
    (0, {}),
    (1, {}),
    (2, {}),
    (3, {}),
])
def test_ladder_next_step_in_german(stage: int, kw: dict) -> None:
    english = lad.next_step(stage, _inputs(**kw))
    with use_lang("de"):
        german = lad.next_step(stage, _inputs(**kw))
    assert german != english
    assert _leftover(german) is None


def test_sale_tax_note_in_german() -> None:
    with use_lang("de"):
        out = sale_tax(proceeds_eur=12_000, cost_eur=8_000, fund_class="aktien", _user=None)
    assert out.note.startswith("Ohne Sparer-Pauschbetrag")
    assert out.estimate and out.not_tax_advice
