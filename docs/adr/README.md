# Architecture decision records

One file per decision, numbered in the order they were taken. A decision is superseded by a new record, never edited (amendments are dated inside the file). The status column is the first word of each file's own status line.

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-unified-portfolio-engine.md) | Unified Portfolio Engine | Accepted |
| [0002](0002-recommendation-discovery-consolidation.md) | Recommendation & Discovery Subsystem Consolidation | Accepted |
| [0003](0003-quant-metrics-conventions.md) | Quant Metrics Conventions & Consolidation | Accepted |
| [0004](0004-regime-jump-model-spike.md) | Regime Jump-Model Spike (`jumpmodels`) | Accepted |
| [0005](0005-vectorized-simulation-architecture.md) | Vectorized Simulation Architecture & Computational Complexity | Accepted |
| [0006](0006-ecb-rate-parsing-and-regime-index.md) | ECB SDMX-JSON Parsing Fix, Regime Index Cutover, Job-Failure Alerting | Accepted |
| [0007](0007-fama-french-europe-factors.md) | Fama-French Factor Source: US → Developed Europe | Accepted |
| [0008](0008-mandate-loop-grammar-constrained-json.md) | Mandate Loop: Grammar-Constrained JSON + Distinct Failure Status | Accepted |
| [0009](0009-discover-recency-penalty.md) | Discover Diversity: Exponential-Decay Recency Penalty | Accepted |
| [0010](0010-openbb-per-purpose-routing.md) | OpenBB Per-Purpose Routing | Accepted |
| [0011](0011-graduation-n-trials-scope.md) | Graduation Gate: `n_trials` Counts Strategy Variants, Not Reviews | Accepted |
| [0012](0012-advisor-holding-scoring-and-sell-cap.md) | Advisor Loop: Holdings Compete as Candidates, Per-Position Sell Cap | Accepted |
| [0013](0013-advisor-cumulative-sell-cap-and-core-floor.md) | Advisor Loop: Trailing-Window Cumulative Sell Cap + Core-Holding Floor | Accepted |
| [0014](0014-analytics-hypertable-writes-and-dossier-grounding.md) | Analytics Hypertable Writes, Regime Coherence, and Dossier Grounding | Accepted |
| [0015](0015-honest-measurement-rebuild.md) | Honest Measurement Rebuild: Research Harness with a Hard Statistical Gate | Accepted |
| [0016](0016-pit-join-duckdb-deferral.md) | PIT Panel Reads: Defer the DuckDB/Polars Migration, Set a Data-Scale Trigger | Accepted |
| [0017](0017-discover-scoring-integrity.md) | Discover Scoring Integrity: Data Honesty, De-duplicated Momentum, Market-Implied Expected Returns | Accepted |
| [0018](0018-trust-evidence-pre-registration.md) | Trust Evidence Pre-Registration: Calendar-Time Tests, a Shadow Ledger, Provenance | Accepted |
| [0019](0019-etf-fund-choice-and-stock-ranking.md) | ETF Fund Choice Rule and the Stock-Ranking Replay | Accepted |
| [0020](0020-tier-b-long-history-preregistration.md) | Tier B: Long-History Tests of ETF Overlays, Pre-Registered | Accepted 2026-10-14, amended the same da |
| [0021](0021-trade-check-shadow.md) | Trade check: does the edge cover the cost? In shadow first | Accepted 2026-10-14 |
| [0022](0022-savings-plan-rules-long-history.md) | Savings-Plan Asset-Mix Rules, Tested on 16 Countries Since 1870, Pre-Registered | Accepted 2026-10-14 |
| [0023](0023-verified-lessons-and-rules-control-mandate.md) | Verified reflection lessons, and Mandate B as a rules control | see file |
| [0024](0024-second-source-prices-filings-and-world-news.md) | Second-source price checks, 8-K filings and world news | see file |
| [0025](0025-capital-ladder-and-paired-promotion.md) | Capital ladder, paired promotion, trials per family, one advisor run a day | Accepted 2026-11-10 |
| [0026](0026-warrants-tracked-not-recommended.md) | Warrants and options: tracked and measured, not recommended | Accepted 2026-11-20 |
| [0027](0027-guarded-derivatives-desk.md) | The guarded derivatives desk (paper first) | Phase 1 |
| [0028](0028-event-desk.md) | the event desk (dynamic CFD signals, paper-scored) | Accepted |
| [0029](0029-algorithmic-trading-section.md) | The algorithmic trading section: evidence first, execution last | Proposed 2026-11-25 |
| [0030](0030-in-app-updater.md) | In-app updater | Accepted |
| [0031](0031-explain-only-assistant.md) | Explain-only assistant: fixed explanation cards, no model | Proposed 2026-12-23 |
