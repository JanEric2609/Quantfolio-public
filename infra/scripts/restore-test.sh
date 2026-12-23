#!/usr/bin/env bash
# Monthly restore test: restore the newest nightly dump into a scratch database, check it, drop it.
# Runs on the Proxmox host as root (/etc/cron.d/quantfolio-restore-test), with restore-db.sh beside it.
# Both are copies installed by hand: a script pulled from the app LXC at run time would let that container
# run code as root on the host. The result goes to the app LXC, where the daily self-check reads it.
set -uo pipefail

APP_CT="${APP_CT:-111}"
DB_CT="${DB_CT:-110}"
SCRATCH="quantfolio_restore_test"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/quantfolio}"
STATUS_FILE="${STATUS_FILE:-/var/lib/quantfolio-backup/restore-test.json}"
RESTORE="${RESTORE:-$(dirname "$(readlink -f "$0")")/restore-db.sh}"

drop_scratch() { pct exec "${DB_CT}" -- su postgres -c "dropdb --if-exists --force ${SCRATCH}"; }

finish() {  # status, detail, dump
  local detail="${2//\\/\\\\}"; detail="${detail//\"/\\\"}"; detail="$(tr '\n\t' '  ' <<<"${detail}" | tr -d '\000-\037')"
  printf '{"status": "%s", "finished_at": "%s", "dump": "%s", "detail": "%s"}\n' \
    "$1" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${3:-}" "${detail}" \
    | pct exec "${APP_CT}" -- sh -c "umask 022; mkdir -p '$(dirname "${STATUS_FILE}")'; cat >'${STATUS_FILE}.tmp' && mv -f '${STATUS_FILE}.tmp' '${STATUS_FILE}'" \
    || echo "ERROR: could not write the status file on LXC ${APP_CT}" >&2
  echo "$1: $2"
  [[ "$1" == ok ]]
}

dump="$(pct exec "${APP_CT}" -- sh -c "ls -1t '${BACKUP_DIR}'/quantfolio-*.dump | head -n 1")"
[[ -n "${dump}" ]] || { finish failed "no dump in ${BACKUP_DIR}"; exit 1; }
drop_scratch || { finish failed "could not drop a leftover ${SCRATCH}" "${dump}"; exit 1; }
trap drop_scratch EXIT

if output="$(APP_CT="${APP_CT}" DB_CT="${DB_CT}" bash "${RESTORE}" "${dump}" "${SCRATCH}" 2>&1)"; then
  echo "${output}"
  finish ok "$(grep -m1 '^Row counts match' <<<"${output}")" "${dump}"
else
  echo "${output}"
  finish failed "$(grep -m3 -E 'ERROR|error' <<<"${output}" || tail -n 3 <<<"${output}")" "${dump}"
fi
