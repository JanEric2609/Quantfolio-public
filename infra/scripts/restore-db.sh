#!/usr/bin/env bash
# Restore a backup-db.sh dump into a NEW database on the DB LXC. Run on the Proxmox host as root:
#
#   pct pull 111 /opt/quantfolio/infra/scripts/restore-db.sh /root/restore-db.sh
#   bash /root/restore-db.sh /var/backups/quantfolio/quantfolio-<STAMP>.dump [new database name]
#
# The dump path is on the app LXC. The script never writes to the live database; swapping a restored copy in is a
# separate, manual step (infra/runbooks/backup-restore.md). Why it runs on the host (restore drill 2026-12-17):
#   - pg_hba only lets the app user into the live database, so the app LXC cannot fill a new one;
#   - the dumps are written by a newer pg_dump than the server's pg_restore can read, so the app LXC's
#     pg_restore turns the dump into SQL and the DB LXC's psql runs it;
#   - TimescaleDB must be created in the SAME version as when the dump was taken, and restored between
#     timescaledb_pre_restore() and timescaledb_post_restore().
set -euo pipefail

usage() { echo "usage: $0 <dump file on the app LXC> [new database, default quantfolio_restored]" >&2; exit 2; }
DUMP="${1:-}"; [[ -n "${DUMP}" ]] || usage
TARGET="${2:-quantfolio_restored}"
APP_CT="${APP_CT:-111}"
DB_CT="${DB_CT:-110}"
LIVE_DB="${LIVE_DB:-quantfolio}"
OWNER="${OWNER:-quantfolio_user}"
export LC_ALL=C

[[ "${TARGET}" =~ ^[a-z_][a-z0-9_]*$ && "${OWNER}" =~ ^[a-z_][a-z0-9_]*$ ]] || { echo "ERROR: bad database or owner name" >&2; exit 2; }
if [[ "${TARGET}" == "${LIVE_DB}" || "${TARGET}" == "postgres" ]]; then
  echo "ERROR: ${TARGET} is not a scratch database. Restore into a new name, then swap (see the runbook)." >&2
  exit 1
fi

WORK="$(mktemp -d)"; trap 'rm -rf "${WORK}"' EXIT
# SQL comes on stdin, so nothing has to survive two layers of shell quoting.
sql() { pct exec "${DB_CT}" -- su postgres -c "psql -X -At -q -v ON_ERROR_STOP=1 -d $1"; }

pct exec "${APP_CT}" -- test -r "${DUMP}" || { echo "ERROR: no dump at ${DUMP} on LXC ${APP_CT}" >&2; exit 1; }
# A corrupt dump must fail here, not after a half-filled database exists.
pct exec "${APP_CT}" -- pg_restore --list "${DUMP}" >/dev/null \
  || { echo "ERROR: ${DUMP} is not a readable pg_dump archive" >&2; exit 1; }
[[ -z "$(echo "SELECT 1 FROM pg_database WHERE datname = '${TARGET}';" | sql postgres)" ]] \
  || { echo "ERROR: ${TARGET} already exists. Drop it first: su postgres -c 'dropdb ${TARGET}' on LXC ${DB_CT}" >&2; exit 1; }

# The TimescaleDB version the dump needs: given, or recorded next to the dump, or the live database's.
TS_VERSION="${TS_VERSION:-$(pct exec "${APP_CT}" -- cat "${DUMP}.timescaledb" 2>/dev/null || true)}"
if [[ -z "${TS_VERSION}" ]]; then
  TS_VERSION="$(echo "SELECT extversion FROM pg_extension WHERE extname = 'timescaledb';" | sql "${LIVE_DB}" 2>/dev/null || true)"
fi
[[ "${TS_VERSION}" =~ ^[0-9]+(\.[0-9]+)+$ ]] \
  || { echo "ERROR: unknown TimescaleDB version of this dump; rerun with TS_VERSION=x.y.z" >&2; exit 1; }

echo "Restoring ${DUMP} into ${TARGET} (TimescaleDB ${TS_VERSION}); this takes several minutes."
echo "CREATE DATABASE ${TARGET} OWNER ${OWNER};" | sql postgres
printf "CREATE EXTENSION IF NOT EXISTS timescaledb VERSION '%s';\nSELECT timescaledb_pre_restore();\n" "${TS_VERSION}" \
  | sql "${TARGET}" >/dev/null
# Owners stay as dumped (no --no-owner): the app user must own its tables after a swap.
pct exec "${APP_CT}" -- pg_restore -f - "${DUMP}" \
  | pct exec "${DB_CT}" -- su postgres -c "psql -X -q -v ON_ERROR_STOP=0 -d ${TARGET}" >/dev/null 2>"${WORK}/errors"
echo "SELECT timescaledb_post_restore();" | sql "${TARGET}" >/dev/null

# A newer pg_restore sets a parameter an older server does not have; every other error is real.
if grep 'ERROR:' "${WORK}/errors" | grep -qv 'unrecognized configuration parameter "transaction_timeout"'; then
  echo "ERROR: the restore reported errors:" >&2
  grep 'ERROR:' "${WORK}/errors" | grep -v 'transaction_timeout' | head -20 >&2
  exit 1
fi

# Every table must hold exactly the rows in the dump (TimescaleDB's own catalogue adds its built-in entries).
pct exec "${APP_CT}" -- pg_restore --data-only -f - "${DUMP}" \
  | awk '/^COPY [^ ]+ .*FROM stdin;/{t=$2; n=0; inside=1; next} inside && $0=="\\."{print t" "n; inside=0; next} inside{n++}' \
  | grep -v '^_timescaledb_catalog\.' >"${WORK}/expected"
awk '{printf "SELECT %c%s %c || count(*) FROM ONLY %s;\n", 39, $1, 39, $1}' "${WORK}/expected" \
  | sql "${TARGET}" >"${WORK}/got"
if ! diff <(sort "${WORK}/expected") <(sort "${WORK}/got") >"${WORK}/diff"; then
  echo "ERROR: row counts differ from the dump:" >&2
  head -20 "${WORK}/diff" >&2
  exit 1
fi
awk '{t++; r+=$2} END {print "Row counts match the dump: " t " tables, " r " rows."}' "${WORK}/got"
echo "SELECT 'schema revision ' || version_num FROM alembic_version;" | sql "${TARGET}"
echo "Restore finished: database ${TARGET}."
