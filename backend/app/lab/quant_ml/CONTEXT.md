# Context: Quant ML

## Responsibility

What is left of the former "ML Studio" after the 2026-12-01 audit:

- `registry.py::save_model`/`load_model` — joblib artefact persistence,
  restricted by `_SAFE_PREFIXES` to a class allow-list on unpickling (a
  `QuantMlModel.artefact_path` is loaded without re-validating its origin, so
  the allow-list is the actual defence). Used by the pooled model and by
  `lab.regime`'s HMM/jump artefacts.
- `labels.py::vol_scaled_forward_return` — the label the pooled model trains
  on (ADR 0015 ruling #24).

Removed on 2026-12-01: the per-ticker pipeline (`features.py`,
`pipelines.py`, `training.py`, triple-barrier and fixed-horizon labels,
`write_signal_rows`). All 43 per-ticker models had been rejected (kappa <= 0),
no job called them any more, and the audit (`research/quantml-audit-2026-12-01.md`)
found `xgb` could never train on its labels and the saved artefact was the
last CV fold's model. Rollback = git revert.

The model Discover serves is `app.lab.quant_lab.pooled_ml` (it needs
`quant_metrics` and `quant_lab.cv`, and a quant_ml edge to either closes the
`foundation -> lab.regime -> quant_ml.registry` package cycle).

## Key collaborators

- In: `app.decision.discover.pipeline` (`stage_ml_signal`, reads only),
  `app.lab.quant_lab.{pooled_ml,signal_batch}`, `app.lab.regime.{hmm_model,jump_model}`.
- Out: nothing above foundation; no `app.decision.*` imports (a layers
  violation and a cycle risk).

## Contract invariants

- Lab-tier: may import `app.foundation`, never `app.decision` or `app.interface`.
- `QuantMlModel.feature_schema_version` is owned by the model that wrote the row
  (`pooled_ml.POOLED_SCHEMA_VERSION` for the pooled model).
