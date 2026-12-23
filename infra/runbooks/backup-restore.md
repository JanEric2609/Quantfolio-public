# Backup and restore

Two layers protect the data:

| Layer | What | Where | Schedule |
|---|---|---|---|
| Database dump | `pg_dump --format=custom` of the `quantfolio` database | `/var/backups/quantfolio/quantfolio-<UTC stamp>.dump` on the app LXC (111) | Nightly 02:15 (`/etc/cron.d/quantfolio-backup`), and before every `quantfolio-update-app` |
| Container snapshot | `vzdump` of every LXC (zstd, snapshot mode) | Proxmox Backup Server storage `proxmox-backups` (10.0.0.12:8007) | Nightly 03:00 (`/etc/pve/jobs.cfg`) |

The dump is the one to restore application data from; the container snapshot
brings back a whole LXC (OS, packages, `.env`). Dumps older than 14 days are
deleted by the nightly run. Dumps sit on the same host as the database, so the
container snapshot on the backup server is the only off-host copy.

The daily self-check (`python -m app.foundation.self_check`) alerts on Telegram
when the last good dump is older than 36 hours, when the backup server does not
answer, or when the nightly run failed. It reads
`/var/lib/quantfolio-backup/status.json`, which `backup-db.sh` writes after
every run.

Until 2026-10-14 root's crontab called a dev-era `backup.sh` that was not
executable and expected the database on localhost; no nightly dump was ever
written, only the pre-update ones. `update-app.sh` now installs the cron file
and removes that line.

## Take a backup now

```bash
# On the app LXC (111), as root
bash /opt/quantfolio/infra/scripts/backup-db.sh
cat /var/lib/quantfolio-backup/status.json
```

## List backups

```bash
ls -lt /var/backups/quantfolio/ | head
tail -n 20 /var/log/quantfolio-backup.log
```

## Check a dump (restore into a scratch database)

Do this once a month; a backup that was never restored is a hope, not a backup.
Everything runs on the Proxmox host; the live database is not touched.

```bash
pct pull 111 /opt/quantfolio/infra/scripts/restore-db.sh /root/restore-db.sh
bash /root/restore-db.sh /var/backups/quantfolio/quantfolio-<STAMP>.dump
# ends with "Row counts match the dump" and the schema revision; then drop the copy:
pct exec 110 -- su postgres -c "dropdb quantfolio_restored"
```

The script restores on the host because the app LXC cannot: `pg_hba.conf` only
admits the app user to the live database, the server's `pg_restore` cannot read
the newer dump format, and TimescaleDB has to be created in the dump's version
(recorded in `<dump>.timescaledb`; for older dumps the live database's version,
or pass `TS_VERSION=x.y.z`).

### The same check, every month, by itself

Install once on the Proxmox host (and again when either script changes):

```bash
install -d -m 0755 /usr/local/lib/quantfolio
pct pull 111 /opt/quantfolio/infra/scripts/restore-db.sh /usr/local/lib/quantfolio/restore-db.sh
pct pull 111 /opt/quantfolio/infra/scripts/restore-test.sh /usr/local/lib/quantfolio/restore-test.sh
chmod 0755 /usr/local/lib/quantfolio/restore-test.sh
pct pull 111 /opt/quantfolio/infra/cron/quantfolio-restore-test /etc/cron.d/quantfolio-restore-test
chmod 0644 /etc/cron.d/quantfolio-restore-test
/usr/local/lib/quantfolio/restore-test.sh    # first run now, about 10 minutes
```

On the 1st of each month at 05:00 it restores the newest dump into
`quantfolio_restore_test`, compares the row counts and drops the copy. A failed
run, or none for 40 days, appears in the attention list and the daily Telegram
self-check. The log is `/var/log/quantfolio-restore-test.log`. The database
server needs free space for one copy of the database.

## Restore the live database

Only after data loss or a failed migration that cannot be rolled forward. The
old database is renamed, not dropped, so this can be undone.

```bash
# On the Proxmox host
pct exec 111 -- bash /opt/quantfolio/infra/scripts/backup-db.sh     # keep what is there now
pct pull 111 /opt/quantfolio/infra/scripts/restore-db.sh /root/restore-db.sh
# builds quantfolio_restored; if the live database is gone and the dump has no .timescaledb file,
# put TS_VERSION=x.y.z (the version it was taken with) in front of the command
bash /root/restore-db.sh /var/backups/quantfolio/quantfolio-<STAMP>.dump
pct exec 111 -- systemctl stop quantfolio-worker quantfolio-api
pct exec 110 -- su postgres -c "psql -d postgres -c 'ALTER DATABASE quantfolio RENAME TO quantfolio_old'"
pct exec 110 -- su postgres -c "psql -d postgres -c 'ALTER DATABASE quantfolio_restored RENAME TO quantfolio'"
pct exec 111 -- bash -c "cd /opt/quantfolio/backend && set -a && . ../.env && set +a && .venv/bin/alembic current"
pct exec 111 -- systemctl start quantfolio-api quantfolio-worker
# once the app is confirmed good:
pct exec 110 -- su postgres -c "dropdb quantfolio_old"
```

A rename is refused while anything is still connected to that database. If the
second rename fails, put the old database back and start the services again:

```bash
pct exec 110 -- su postgres -c "psql -d postgres -c 'ALTER DATABASE quantfolio_old RENAME TO quantfolio'"
pct exec 111 -- systemctl start quantfolio-api quantfolio-worker
```

If the code on disk is newer than the dump's alembic revision, run
`.venv/bin/alembic upgrade head` before starting the services.

## Restore a whole container

From the Proxmox web UI (Datacenter → Backup storage → `proxmox-backups`) or:

```bash
# On the Proxmox host
pvesm list proxmox-backups | grep vzdump-lxc-111
pct stop 111
pct restore 111 <volume id from the list> --force
pct start 111
```

## When the backup server is down

`pvesm status` shows `proxmox-backups` as `inactive` and the nightly vzdump
task fails with "No route to host". Start the backup server (or fix its
address in Datacenter → Storage); the next nightly run picks it up. Until
then only the local dumps exist.
