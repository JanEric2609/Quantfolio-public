"""quant_ml.registry: the allow-listed model store the pooled model and the regime models use."""
from __future__ import annotations

from typing import Any

import numpy as np
import pytest


class TestSafeUnpickler:
    def test_rejects_non_pipeline_object(self, tmp_path: Any) -> None:
        import joblib

        from app.lab.quant_ml.registry import load_model

        path = tmp_path / "model" / "pipeline.joblib"
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"not": "a pipeline"}, path)
        with pytest.raises(ValueError, match="not a sklearn Pipeline"):
            load_model("model", base=str(tmp_path))

    def test_rejects_unsafe_pipeline_step(self) -> None:
        from unittest.mock import MagicMock

        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler

        from app.lab.quant_ml.registry import _validate_pipeline

        bad = MagicMock()
        type(bad).__module__ = "malicious.evil"
        with pytest.raises(ValueError, match="unsafe module"):
            _validate_pipeline(Pipeline([("sc", StandardScaler()), ("bad", bad)]))

    def test_save_load_roundtrip(self, tmp_path: Any) -> None:
        from sklearn.linear_model import Ridge
        from sklearn.pipeline import Pipeline

        from app.lab.quant_ml.registry import load_model, save_model

        rng = np.random.default_rng(0)
        X = rng.normal(size=(50, 3))
        y = X[:, 0] + rng.normal(size=50) * 0.1
        pipe = Pipeline([("model", Ridge(alpha=1.0))]).fit(X, y)
        save_model(pipe, "m", base=str(tmp_path))
        np.testing.assert_allclose(load_model("m", base=str(tmp_path)).predict(X), pipe.predict(X))
