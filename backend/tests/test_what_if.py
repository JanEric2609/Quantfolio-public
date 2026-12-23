"""One-market shocks with the book's measured link."""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np

from app.foundation import what_if


def _series(values: np.ndarray) -> dict[str, float]:
    return {(date(2018, 1, 1) + timedelta(days=i)).isoformat(): float(v) for i, v in enumerate(values)}


def _factor(n: int = 1500, seed: int = 1) -> np.ndarray:
    return np.random.default_rng(seed).normal(0, 0.01, n)


def test_book_equal_to_factor_moves_one_for_one() -> None:
    f = _series(_factor())
    hit = what_if.conditional_move(f, f, -0.2)
    assert hit is not None and hit["move"] == -0.2 and hit["link"] == 1.0


def test_half_as_sensitive_book_loses_half() -> None:
    f = _factor()
    hit = what_if.conditional_move(_series(0.5 * f), _series(f), -0.2)
    assert hit is not None and hit["move"] == -0.1


def test_short_history_is_left_out() -> None:
    f = _series(_factor(100))
    assert what_if.conditional_move(f, f, -0.2) is None
    assert what_if.what_if_report(f, {"EUNL.DE": f}, 1000.0) == []


def test_report_is_worst_first_and_in_euros() -> None:
    f, g = _factor(seed=1), _factor(seed=2)
    book = _series(f)
    rows = what_if.what_if_report(book, {"EUNL.DE": _series(f), "4GLD.DE": _series(g)}, 1000.0)
    assert [r["id"] for r in rows] == ["world", "gold"]
    assert rows[0]["change_eur"] == -200.0
    assert abs(rows[1]["link"]) < 0.3


def test_book_what_if_reports_why_when_empty(monkeypatch) -> None:
    from app.foundation import tail_risk

    monkeypatch.setattr(tail_risk, "book_return_inputs", lambda db, u: {"ok": False, "reason": "No synced securities yet."})
    out = what_if.book_what_if(None, "u")  # type: ignore[arg-type]
    assert out["available"] is False and out["estimate"] is True


def test_book_what_if_builds_the_book_from_weights(monkeypatch) -> None:
    from app.foundation import tail_risk

    f = _series(_factor())
    monkeypatch.setattr(tail_risk, "book_return_inputs",
                        lambda db, u: {"ok": True, "total": 2000.0, "weights": {"a": 1.0}, "series": {"a": f}})
    monkeypatch.setattr(tail_risk, "_daily_returns", lambda db, s, d: f if s == "EUNL.DE" else {})
    out = what_if.book_what_if(None, "u")  # type: ignore[arg-type]
    assert out["available"] and out["rows"][0]["change_eur"] == -400.0


def test_a_book_closing_earlier_than_the_factor_is_not_understated() -> None:
    """A book that IS the US index, priced at 17:30: the last third of each US day lands on the book's next day."""
    rng = np.random.default_rng(3)
    early, late = rng.normal(0, 0.008, 2500), rng.normal(0, 0.0057, 2500)
    factor = early + late
    book = early + np.concatenate([[0.0], late[:-1]])
    hit = what_if.conditional_move(_series(book), _series(factor), -0.2)
    assert hit is not None and -0.22 < hit["move"] < -0.17
