# ADR 0030: In-app updater

Status: Accepted (2026-12-16)

## Context
Deploying means running `quantfolio-update` on the Proxmox host console. The owner wants a button in the app. The app runs in an unprivileged container and must not gain the power to run host commands.

## Decision
A request/status handshake, pull-based from the host:

1. **App (Settings > Status > Updates, admin only).** `POST /api/admin/updater/run` takes one field, `mode`: `check`, `update` or `update_llm`. It refuses when a request is queued or a run is active, writes one JSON request file into `/var/lib/quantfolio/updater/inbox/` in the app container. That `inbox` is the only app-writable place; the parent (where the host pushes `status.json`) is root-owned, so the app cannot plant a symlink that redirects the root-side write and writes an audit event.
2. **Host agent** (`infra/scripts/updater-agent.sh`, a root systemd timer every 30 s). It reads the file with `pct exec`, deletes it before acting, validates id, mode and age against fixed rules, never executes request content, and takes a `flock` so two deploys never overlap. At most one real update per 5 minutes.
3. **Preflight first.** Every run starts with `quantfolio-update --check`. If it fails, nothing changes. A real update then runs the existing orchestrator, which already backs up the database before migrating and verifies health.
4. **Status** is pushed back by the host (`pct push`) with a log tail; the screen polls it.
5. **Steps** (2026-12-25): `quantfolio-update` itself pushes `progress.json` into the same root-owned folder, one step per `==>` line of the per-LXC scripts. It only reports and can never fail a deploy. The full-screen overlay (admins only) reads it through the same endpoint, survives the API restart, and reloads into the new build when the run succeeds.

## Consequences
- No new network path and no credential in the app: a compromised app can at most request the same update the owner would run, rate-limited to one per 5 minutes.
- A failed update leaves the previous steps' rollback story unchanged (`infra/runbooks/rollback.md`); the screen says so.
- The host install is a one-time manual step (`docs/runbooks/in-app-updater.md`).
