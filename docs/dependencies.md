# Dependencies: versions, caps and when to look again

Reviewed 2026-12-23. Next review: **2027-03-23**, then quarterly (roadmap L-D4).

## How versions reach production

- `backend/requirements.lock` is what runs. `infra/scripts/update-app.sh` and
  `update-server.sh` pass it to pip with `-c`, and CI installs with it as
  constraints (torch excepted: CI uses the CPU wheel).
- Before 2026-12-23 the update scripts ignored the lock, and pip keeps whatever
  is already installed, so the app host ran packages months behind it.
- npm: `frontend/package-lock.json`, installed with `npm ci`.

Change one package and recompile (`--python-version` is the oldest Python the
app must install on, so keep it):

```bash
cd backend
uv pip compile pyproject.toml --universal --python-version 3.11.2 \
  --extra dev --extra bert -o requirements.lock -P <package>==<version>
```

Audit:

```bash
pip-audit -r requirements.lock --no-deps --disable-pip   # drop the git+ line first
cd ../frontend && npm audit
```

## Supported runtimes

| Runtime | Production today | CI | Support ends | Next step |
|---|---|---|---|---|
| Python | 3.11.2 (Debian 12) | 3.11 | 3.11: Oct 2027 | Move with the Debian 13 upgrade, before Oct 2027 |
| Node (web build) | 20 until `upgrade-node24.sh` is run | 24 | 20: ended Apr 2026; 24: Apr 2028 | Run `infra/scripts/upgrade-node24.sh` once on the web container; move to 26 before Apr 2028 |
| Debian | 12 | n/a | LTS June 2028 | Debian 13 brings Python 3.13 |

`requires-python` stays `>=3.11`.

## Caps and holds

| Package | Held at | Why | Look again when |
|---|---|---|---|
| pandas | `<3` | 3.x changes the datetime unit; broke vectorbt trade counts. Figures could change | vectorbt is verified on 3.x, and figures are compared |
| pydantic | `<2.14` | 2.14 removes the Decimal `pattern` from the API contract. Gains nothing | A security fix needs it |
| sqlalchemy | `<2.1` | 2.1 gives dozens of type errors. Gains nothing | 2.0 stops getting fixes |
| plotly | `<7` | vectorbt chart templates break (6 tests failed, 2026-11-25) | Next review, together with vectorbt |
| vectorbt | lock 1.0.0 | Test oracle; an upgrade gains nothing | With plotly |
| torch | lock 2.12.0 | Advisory fixed in 2.13 affects `torch.jit.script` only, which the app does not call. An upgrade downloads several GB to a disk with under 8 GB free | quant_rl removal (March 2027 decision) |
| setuptools | `<82` (torch) | 81.0.0 still has advisories fixed in 83/84; they concern building or installing untrusted packages | With torch |
| soupsieve | 2.10 on Python `<3.11.5` | The 3.x/4.x denial-of-service fixes need Python 3.11.5. The app writes its own selectors | Python upgrade |
| lightgbm | 4.7.0 and older | Advisory on loading crafted model files, no fixed release. Models are the app's own | A fixed release exists |
| pillow | 13.0.0 | One advisory has no fix (`ImageMath`, unused) | A fixed release exists |
| websockets | `<17` | Gains nothing | Next review |
| duckdb | `<2` | 2.0 passed the PIT tests, gains nothing | Next review |
| ruff | `<0.16` | 0.16.0 pulled whole rule families into the config | Next review |
| fints | `<6` | Upstream has little maintenance capacity | Upstream releases 6 |
| jumpmodels | `==0.1.1` | Live regime model, upstream dormant | Upstream releases |
| echarts-for-react | `~3.0.6` | 3.1 breaks the `esm/core` import | Next review |
| npm majors (react-table 9, framer-motion, lucide-react, @hookform/resolvers) | current major | No advisory; each is a migration | When the feature work needs one |

`npm audit`: no findings on 2026-12-23.
