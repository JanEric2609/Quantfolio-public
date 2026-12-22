"""L-E10: nothing that reads a time series may train on the future.

K-fold (shuffled or not) and random train/test splits put later rows into the training set. Walk-forward with a
purge and an embargo is :func:`app.lab.quant_lab.cv.purged_embargo_splits`.
"""
import ast
from pathlib import Path

from app.lab.quant_lab.cv import purged_embargo_splits

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = {
    "KFold", "StratifiedKFold", "GroupKFold", "RepeatedKFold", "RepeatedStratifiedKFold", "ShuffleSplit",
    "StratifiedShuffleSplit", "LeaveOneOut", "LeavePOut", "cross_val_score", "cross_validate", "cross_val_predict",
    "GridSearchCV", "RandomizedSearchCV",
}


def _violations(source: str) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("sklearn"):
            found += [a.name for a in node.names if a.name in FORBIDDEN]
        elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN:
            found.append(node.attr)
        if isinstance(node, ast.Call):
            name = getattr(node.func, "id", getattr(node.func, "attr", ""))
            if name == "train_test_split" and not any(
                k.arg == "shuffle" and isinstance(k.value, ast.Constant) and k.value.value is False for k in node.keywords
            ):
                found.append("train_test_split without shuffle=False")
    return found


def test_no_shuffled_or_k_fold_validation_in_app_or_scripts():
    bad = {
        str(p.relative_to(ROOT)): v
        for folder in ("app", "scripts") for p in (ROOT / folder).rglob("*.py")
        if (v := _violations(p.read_text(encoding="utf-8")))
    }
    assert not bad, f"use purged_embargo_splits for time series: {bad}"


def test_the_check_catches_the_usual_forms():
    assert _violations("from sklearn.model_selection import KFold") == ["KFold"]
    assert _violations("model_selection.cross_val_score(m, x, y, cv=5)") == ["cross_val_score"]
    assert _violations("train_test_split(x, y)") and not _violations("train_test_split(x, y, shuffle=False)")


def test_purged_split_keeps_training_strictly_before_the_test_block_with_a_gap():
    for fold in purged_embargo_splits(600, purge_days=10):
        assert fold.train_positions.max() < fold.test_positions.min() - 10 + 1
