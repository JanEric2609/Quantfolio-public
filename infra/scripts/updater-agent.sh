#!/usr/bin/env bash
# status.json lives in $DIR (root-owned, app cannot write there); the app can only write $DIR/inbox,
# so a planted symlink can never redirect the root-side pct push.
# Host-side half of the in-app updater (ADR 0030). Runs as root on the Proxmox host
# from quantfolio-updater.timer. Reads ONE request file from the app LXC, accepts
# only the modes below, runs `quantfolio-update --check` first and the real update
# only if that passes, then pushes a status file back. It never executes request content.
set -uo pipefail

APP_CTID="${APP_CTID:-111}"
DIR="${UPDATER_DIR:-/var/lib/quantfolio/updater}"
STATE="/var/lib/quantfolio-updater-agent"
LOG="${STATE}/last.log"
MIN_GAP_S=300   # at most one real update per 5 minutes
MAX_AGE_S=600   # ignore requests older than 10 minutes

mkdir -p "$STATE"
exec 9>"${STATE}/lock"
flock -n 9 || exit 0   # another run in progress: never two deploys at once

pct status "$APP_CTID" 2>/dev/null | grep -q "status: running" || exit 0
raw="$(pct exec "$APP_CTID" -- sh -c "test -f '$DIR/inbox/request.json' && timeout 5 head -c 4096 '$DIR/inbox/request.json'" 2>/dev/null)" || exit 0
[[ -n "$raw" ]] || exit 0
pct exec "$APP_CTID" -- rm -f "$DIR/inbox/request.json"   # consume first: a crash never replays a deploy

parsed="$(printf '%s' "$raw" | python3 -c '
import json,re,sys,datetime
try:
    d=json.load(sys.stdin)
    assert isinstance(d,dict)
    i,m,t=d["id"],d["mode"],d["requested_at"]
    assert re.fullmatch(r"[0-9a-f]{32}",i) and m in ("check","update","update_llm")
    age=(datetime.datetime.now(datetime.timezone.utc)-datetime.datetime.fromisoformat(t)).total_seconds()
    print(i,m,int(age))
except Exception:
    sys.exit(1)
')" || { echo "$(date -u +%FT%TZ) rejected malformed request" >>"${STATE}/agent.log"; exit 0; }
read -r REQ_ID MODE AGE <<<"$parsed"

push_status() { # state, mode, message
  local tmp; tmp="$(mktemp)"
  python3 - "$REQ_ID" "$1" "$2" "$3" "$STARTED" "$(date -u +%FT%TZ)" "$LOG" >"$tmp" <<'PY'
import json,sys
rid,state,mode,msg,started,now,log=sys.argv[1:8]
try: tail=open(log,errors="replace").read()[-6000:]
except OSError: tail=""
print(json.dumps({"id":rid,"state":state,"mode":mode,"message":msg,"started_at":started,
  "finished_at":None if state=="running" else now,"log_tail":tail}))
PY
  pct push "$APP_CTID" "$tmp" "$DIR/status.json" --perms 0644 >/dev/null 2>&1
  rm -f "$tmp"
}

STARTED="$(date -u +%FT%TZ)"
: >"$LOG"
if (( AGE > MAX_AGE_S )); then push_status failed "$MODE" "Request was older than 10 minutes and was ignored. Nothing changed."; exit 0; fi

if [[ "$MODE" != "check" && -f "${STATE}/last_update" ]]; then
  gap=$(( $(date +%s) - $(cat "${STATE}/last_update") ))
  if (( gap < MIN_GAP_S )); then push_status failed "$MODE" "Another update ran ${gap}s ago. Nothing changed."; exit 0; fi
fi

push_status running "$MODE" "Preflight check"
if ! timeout 300 quantfolio-update --check >>"$LOG" 2>&1; then
  push_status failed "$MODE" "Preflight failed. Nothing was changed; the running version is intact."; exit 0
fi
if [[ "$MODE" == "check" ]]; then push_status ok "$MODE" "Preflight passed. An update can run."; exit 0; fi

date +%s >"${STATE}/last_update"
push_status running "$MODE" "Updating (database is backed up first)"
args=(); [[ "$MODE" == "update_llm" ]] && args=(--with-llm)
if timeout 3000 quantfolio-update "${args[@]}" >>"$LOG" 2>&1; then
  push_status ok "$MODE" "Update finished and health checks passed. Reload the page twice."
else
  push_status failed "$MODE" "Update failed; see the log. Rollback steps: infra/runbooks/rollback.md."
fi
