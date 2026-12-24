<div align="center">

# Quantfolio

**A self-hosted portfolio and research platform for one household in Germany, where every idea has to beat a plain MSCI World ETF on paper before it earns real weight.**

[![CI](https://github.com/JanEric2609/Quantfolio-public/actions/workflows/ci.yml/badge.svg)](https://github.com/JanEric2609/Quantfolio-public/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![Tests](https://img.shields.io/badge/tests-5%2C000%2B-brightgreen)

</div>

<p align="center">
  <img src="docs/images/home.png" alt="Quantfolio home screen" width="49%">
  <img src="docs/images/discover.png" alt="Discover: the idea funnel" width="49%">
</p>

Quantfolio syncs accounts at DKB, Scalable Capital and Trading 212 (read-only) into one book, estimates the German tax on it, plans the monthly contribution, and runs a research loop that is scored against a passive benchmark with honest statistics. It is a personal project, published as-is. Nothing in it is financial or tax advice.

## Highlights

- **Statistical rigour is the point.** Backtests report the deflated Sharpe ratio and the probability of backtest overfitting (CSCV), and say "insufficient evidence" when that is the answer. Forward results use anytime-valid e-processes, multiple-testing corrections (Holm, e-BH) and Newey-West intervals; trials are counted per family so the penalty matches what was actually searched.
- **Pre-registration.** Strategy cells, pass rules and hashes are fixed in code before any forward data arrives (ADRs [0018](docs/adr/0018-trust-evidence-pre-registration.md), [0020](docs/adr/0020-tier-b-long-history-preregistration.md), [0028](docs/adr/0028-event-desk.md)). A strategy earns weight on a capital ladder (0 % to tuition to 10 % to 15 %) only from skill and harm evidence against MSCI World ([ADR 0025](docs/adr/0025-capital-ladder-and-paired-promotion.md)).
- **Safe by construction.** Read-only at every bank and broker, paper-only for anything that looks like trading, with broker allow-lists and desk limits fixed in code rather than settings.
- **Enforced architecture.** Four layers with import-linter contracts, an import-cycle ledger, a shared-kernel duplicate check and an OpenAPI contract gate in CI, plus 5,000+ tests.
- **German tax engine.** FIFO lots, Teilfreistellung, Vorabpauschale, loss pots, allowances, ECB-rate conversions; every output marked `estimate: true`.
- **Local-first.** Secrets encrypted at rest, the LLM runs on your own server, and a PWA front end that works on desktop and phone.

## What the evidence says so far

The measurement is the product, so the honest results sit up front. None of this is investment advice.

- **Most ideas failed their gate, and the code says so.** The per-ticker ML classifiers were all rejected (43 of 43) and removed; the one cross-sectional model that remains must clear a pre-registered gate (mean out-of-sample rank IC, Newey-West t-statistic, and an edge over its best single-feature parent) before anything reads it, and nothing ML feeds the desk or the plan (see [`pooled_ml.py`](backend/app/lab/quant_lab/pooled_ml.py) for the spec and [gate calibration](docs/research/2026-11-12-gate-calibration.md)).
- **A small edge cannot be proven on a small account.** A Sharpe ratio of 0.5 needs about 25 years of one account's results to show; more paper strategies mostly spend the multiple-testing budget. So paper trading here measures costs, behaviour and rule hygiene rather than promising alpha ([ADR 0029](docs/adr/0029-algorithmic-trading-section.md), [literature review](docs/research/2026-11-25-algo-trading-literature.md)).
- **A local language model reads, it does not trade.** A 9-billion-parameter model labels and summarises news; headline direction is not treated as an edge, so nothing it says opens a position ([event-desk edge research](docs/research/2026-11-25-event-cfd-edge-research.md), [LLM protocol](docs/research/2026-11-12-llm-ab-protocol.md) for how its prose is checked).
- **Champions are promoted only by a paired test** on matched shadow forecasts, and capital weight comes from a ladder that needs skill and harm e-processes to agree ([ADR 0025](docs/adr/0025-capital-ladder-and-paired-promotion.md)).

## Checks that run on every change

| Gate | What it enforces |
|---|---|
| 11 import-linter contracts | The four-layer order, facade-only access to the decision packages, nothing below the interface imports it |
| Import-cycle ledger | Zero module cycles; the ledger may only shrink |
| Shared-kernel check | One implementation of each metric, indicator and fee table; a second copy fails |
| OpenAPI contract (about 420 operations) | A snapshot of the API; oasdiff fails a breaking change |
| Endpoint-to-screen ledger | A new endpoint no page calls fails; the list of unwired ones may only shrink |
| Schemathesis security scan | Every operation fuzzed with and without a session; no 5xx, no route open by accident |
| Browser smoke test | Every page opened on a desktop and a phone viewport; one `h1`, no uncaught error |
| Privacy sweep | No personal address, home path, account id or token in the repository |
| 5,000+ tests | Real in-memory database, only the network mocked; an 80 % diff-coverage gate on changed lines |

## Architecture

```mermaid
flowchart TB
    subgraph IF["interface/ - FastAPI transport"]
      A1["REST routers, auth, response envelope"]
    end
    subgraph DE["decision/ - the live loop"]
      A2["Discover, advisor, LLM mandates, paper books, capital ladder, verification"]
    end
    subgraph LA["lab/ - research and measurement"]
      A3["Backtest engine, trial ledger, CSCV/PBO, regime model, forward lab, ML"]
    end
    subgraph FO["foundation/ - infrastructure and shared kernels"]
      A4["Data and providers, brokers (read-only), tax, quant metrics, persistence"]
    end
    IF --> DE --> LA --> FO
```

Each layer may import only the layers below it; the order is enforced by import-linter contracts in CI. Every package has a `CONTEXT.md` with its job, public surface and exceptions. Process entry points (`main.py`, `worker.py`) sit beside the layers. Decisions are recorded as numbered [ADRs](docs/adr/README.md) (an index with each one's status).

<p align="center">
  <img src="docs/images/learn.png" alt="Learn: how Quantfolio works" width="80%">
</p>

## What it does

- **One book across brokers.** DKB (FinTS, read-only), Scalable Capital (the official `sc` CLI behind a read-only wrapper) and Trading 212 (its REST API, GET requests only) are synced into one view, with the split per broker, cash, and a time-weighted return against MSCI World in EUR.
- **This month.** How much to contribute and where: target weights from covariance-only allocation (equal, inverse-volatility, minimum variance, risk parity, HRP with a Ledoit-Wolf covariance) and ±5 pp rebalancing bands, so contributions fill the underweights and a sale only happens on a breach.
- **German tax estimates.** FIFO lots per depot, Teilfreistellung by fund class, Vorabpauschale, loss pots, allowances and NV certificates per bank, foreign trades at the ECB rate of their day. Every number is marked as an estimate; the broker's statement is the source of truth.
- **Warrants and options you hold.** A warrant synced from Scalable is tracked as a derivative, not a fund: enter its expiry, ratio and strike currency once and it shows the implied volatility, delta, time decay per day, break-even and value at expiry, with a warning a week before expiry. The app measures options in the Quant Lab (what a protective put costs, what an issuer charges) and does not recommend them ([ADR 0026](docs/adr/0026-warrants-tracked-not-recommended.md)).
- **Wealth projection.** Ten thousand paths in today's euros from a published long-run return estimate, with fat tails and uncertainty about the return itself.
- **Ideas, measured.** Discover screens a universe and writes dossiers with a local LLM; an advisor loop and two LLM mandates trade them on paper next to a passive MSCI World book. "Can I trust it?" scores every call after its horizon, with the rebalance date as the unit, exact and Newey-West intervals and anytime-valid evidence corrected for multiple looks (e-BH). Backtests report the deflated Sharpe ratio and the probability of backtest overfitting, and say "insufficient evidence" when that is the answer.
- **Everything else.** A budget with envelopes and subscriptions, a watchlist (a tab of Discover), news from RSS and providers, a Quant Lab, local LLM chat, Telegram alerts and a Control Center for settings, connections and diagnostics.

## Safety

- **Read-only at every bank and broker.** No payment initiation at DKB; the FinTS TAN is always approved by you in the DKB app. At Scalable, `sc` runs only through a root-owned wrapper with a read-only login and an empty trade allow-list ([docs/scalable.md](docs/scalable.md)). At Trading 212 the client builds only GET requests to a fixed list of paths ([docs/trading212.md](docs/trading212.md)).
- **No trading.** Accepting a recommendation records your decision and links to the security at your broker; you place the order yourself, and the next sync notices it.
- **Secrets are encrypted** at rest (Fernet), never logged, and never stored in plain settings.

## Quick start (development)

Requirements: Python 3.11+, Node 24, and optionally Redis. SQLite is fine for development; production uses PostgreSQL 16 with TimescaleDB and pgvector.

```bash
cp .env.example .env          # defaults work for local development

cd backend
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload          # http://localhost:8000

cd ../frontend                                    # in a second terminal
npm install
npm run dev                                       # http://localhost:5173
```

The first account you register becomes the admin. It needs the one-time setup token, which the backend logs at WARNING on start ("FIRST-RUN SETUP") and writes to `DATA_DIR/setup_token` (or set `SETUP_TOKEN` in `.env`).

Market data works out of the box through yfinance. The LLM features need an OpenAI-compatible endpoint (llama.cpp locally, or a cloud key in the Control Center); DKB needs your online-banking login; Scalable needs the `sc` CLI on the server. Each degrades on its own when missing.

Want to look around without connecting anything? `make demo` seeds a throwaway database with an invented book and starts the API and the UI (log in as `demo`; details in [docs/demo.md](docs/demo.md)).

## Tests and checks

```bash
cd backend
.venv/bin/ruff check app/
.venv/bin/lint-imports                            # the architecture contracts
.venv/bin/pytest -n 6                             # ~5,000 tests

cd ../frontend
npm run build && npx vitest run
```

[AGENTS.md](AGENTS.md) lists the full gate (migration dry-run, import cycles, the OpenAPI contract) and the conventions.

## Layout

```
backend/app/
  interface/    FastAPI routers
  decision/     the live loop: Discover, advisor, mandates, paper portfolios, verification
  lab/          research and measurement: backtest engine, trial ledger, regime model, ML
  foundation/   data, providers, brokers, tax, quant kernels, persistence
frontend/       React, TypeScript, Vite
infra/          Proxmox LXC manifests, systemd units, Caddy, update scripts
docs/           feature and operations docs, ADRs, the API contract
```

Each layer may import only the layers below it; import-linter enforces it. Each package has a `CONTEXT.md` describing its job and public surface.

## Deployment

The reference deployment is four Proxmox LXCs (database, API and scheduler, LLM, web with Caddy), reached over Tailscale for HTTPS and passkeys. See [docs/deployment.md](docs/deployment.md); updates run through `quantfolio-update` on the host.

## Documentation

[docs/README.md](docs/README.md) is the index: Scalable, the tax cockpit, the Quant Lab, research, deployment, runbooks and the architecture decision records.

## Contributing

Issues and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md), the [code of conduct](CODE_OF_CONDUCT.md) and, for vulnerabilities, [SECURITY.md](SECURITY.md). Accessibility: [ACCESSIBILITY.md](ACCESSIBILITY.md).

## Credits

Much of the code was written with [Claude Code](https://claude.com/claude-code), Anthropic's coding agent, working under the owner's direction and review.

## License

[MIT](LICENSE). Security issues: see [SECURITY.md](SECURITY.md).
