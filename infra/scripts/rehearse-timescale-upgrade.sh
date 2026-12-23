#!/usr/bin/env bash
# Rehearse a TimescaleDB extension upgrade, and the way back, in a throwaway Docker container.
# Needs Docker only. It never connects to the real database.
#
#   bash infra/scripts/rehearse-timescale-upgrade.sh [dump file] [from version] [to version]
#
# Without a dump it makes a small compressed hypertable; with a copied nightly dump it rehearses on the
# real data (delete the copy afterwards). Order and back-out: infra/runbooks/timescaledb-upgrade.md.
set -euo pipefail

DUMP="${1:-}"
FROM="${2:-2.27.1}"
TO="${3:-2.32.1}"
PG="${PG_MAJOR:-16}"
# pg_dump 18 writes the nightly dumps; an older pg_restore cannot read them.
DUMP_TOOL_IMAGE="${DUMP_TOOL_IMAGE:-postgres:18}"
NAME="ts-rehearsal-$$"

fail() { echo "FAILED: $*" >&2; exit 1; }
[[ -z "${DUMP}" || -r "${DUMP}" ]] || fail "no dump at ${DUMP}"

WORK="$(mktemp -d)"
trap 'docker rm -f "${NAME}" >/dev/null 2>&1 || true; rm -rf "${WORK}"' EXIT

docker run -d --name "${NAME}" -e POSTGRES_PASSWORD=rehearsal "timescale/timescaledb:${TO}-pg${PG}" >/dev/null
# The image starts a temporary server first; only the final one listens on TCP.
for _ in $(seq 60); do docker exec "${NAME}" pg_isready -q -h 127.0.0.1 && break; sleep 2; done
docker exec "${NAME}" pg_isready -q -h 127.0.0.1 || fail "the database did not start"

# One psql session per call: ALTER EXTENSION must be the first command of its session.
sql() { docker exec -i "${NAME}" psql -X -q -At -v ON_ERROR_STOP=1 -U postgres -d "$1"; }
version() { echo "SELECT extversion FROM pg_extension WHERE extname='timescaledb';" | sql "$1"; }
counts() {
  sql "$1" <<'SQL'
SELECT format('%I.%I', schemaname, tablename) || ' ' ||
       (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I.%I', schemaname, tablename), false, true, '')))[1]::text
FROM pg_tables
WHERE schemaname NOT IN ('pg_catalog', 'information_schema') AND schemaname NOT LIKE '\_timescaledb%' AND schemaname NOT LIKE 'timescaledb\_%'
ORDER BY 1;
SQL
}
create_at() {  # database, extension version
  echo "CREATE DATABASE $1;" | sql postgres
  # A new database gets the image's newest version from the template; replace it.
  printf "DROP EXTENSION IF EXISTS timescaledb CASCADE;\n" | sql "$1"
  printf "CREATE EXTENSION timescaledb VERSION '%s';\n" "$2" | sql "$1"
}
restore_sql() {  # database, SQL on stdin
  echo "SELECT timescaledb_pre_restore();" | sql "$1" >/dev/null
  docker exec -i "${NAME}" psql -X -q -v ON_ERROR_STOP=0 -U postgres -d "$1" >/dev/null 2>"${WORK}/errors"
  echo "SELECT timescaledb_post_restore();" | sql "$1" >/dev/null
  if grep 'ERROR:' "${WORK}/errors" | grep -v 'transaction_timeout' | grep -qv 'role .* does not exist'; then
    grep 'ERROR:' "${WORK}/errors" | head -10 >&2; fail "the restore into $1 reported errors"
  fi
}

echo "1. Database with TimescaleDB ${FROM} on PostgreSQL ${PG}"
create_at rehearsal "${FROM}"
if [[ -n "${DUMP}" ]]; then
  docker run --rm -i -v "$(readlink -f "${DUMP}"):/in.dump:ro" "${DUMP_TOOL_IMAGE}" pg_restore --no-owner --no-acl -f - /in.dump \
    | restore_sql rehearsal
else
  sql rehearsal <<'SQL' >/dev/null
CREATE TABLE bars (ts timestamptz NOT NULL, symbol text NOT NULL, close double precision);
SELECT create_hypertable('bars', 'ts', chunk_time_interval => INTERVAL '30 days');
INSERT INTO bars SELECT d, s, random() FROM generate_series(now() - INTERVAL '2 years', now(), INTERVAL '1 day') d,
  unnest(ARRAY['A','B','C']) s;
ALTER TABLE bars SET (timescaledb.compress, timescaledb.compress_segmentby = 'symbol');
SELECT compress_chunk(c) FROM show_chunks('bars', older_than => INTERVAL '90 days') c;
SQL
fi
[[ "$(version rehearsal)" == "${FROM}" ]] || fail "expected ${FROM}, got $(version rehearsal)"
counts rehearsal >"${WORK}/before"
docker exec "${NAME}" pg_dump -U postgres --format=plain rehearsal >"${WORK}/before.sql" 2>/dev/null
echo "   $(wc -l <"${WORK}/before") tables counted, pre-upgrade dump taken"

echo "2. ALTER EXTENSION timescaledb UPDATE TO ${TO}"
start=$(date +%s)
echo "ALTER EXTENSION timescaledb UPDATE TO '${TO}';" | sql rehearsal
[[ "$(version rehearsal)" == "${TO}" ]] || fail "still on $(version rehearsal)"
counts rehearsal | diff "${WORK}/before" - || fail "row counts changed in the upgrade"
echo "   done in $(($(date +%s) - start)) s, row counts unchanged"

echo "3. Way back: restore the pre-upgrade dump at ${FROM}"
create_at backout "${FROM}"
restore_sql backout <"${WORK}/before.sql"
[[ "$(version backout)" == "${FROM}" ]] || fail "expected ${FROM}, got $(version backout)"
counts backout | diff "${WORK}/before" - || fail "row counts differ after the way back"
echo "   row counts match"

echo "4. Direct downgrade (expected to be refused across several minor versions)"
if echo "ALTER EXTENSION timescaledb UPDATE TO '${FROM}';" | sql rehearsal >/dev/null 2>&1; then
  echo "   the server accepted it; do not rely on it, the dump is the tested way back"
else
  echo "   refused: the pre-upgrade dump is the only way back"
fi
echo "PASSED: ${FROM} -> ${TO}"
