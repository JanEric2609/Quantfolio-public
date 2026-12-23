# Upgrading TimescaleDB (2.27.1 to 2.32.1)

Update the extension inside PostgreSQL 16 first; the PostgreSQL major upgrade is a separate, later step.
2.32.1 supports PostgreSQL 16 to 18. Rehearsed on 23 December 2026 on throwaway containers with test data:
the upgrade keeps every row, and a direct downgrade to 2.27.1 is refused. **The only tested way back is the
dump taken before the upgrade.**

## Rehearse (any machine with Docker; nothing live is touched)

```bash
bash infra/scripts/rehearse-timescale-upgrade.sh                               # test data
bash infra/scripts/rehearse-timescale-upgrade.sh quantfolio-<STAMP>.dump       # a copied nightly dump
```

It must end with `PASSED`. The dump holds everything the app stores: delete the copy afterwards.

## Upgrade the live database (only after a passed rehearsal on a real dump)

On the Proxmox host:

```bash
pct exec 111 -- systemctl stop quantfolio-worker quantfolio-api
pct exec 111 -- bash /opt/quantfolio/infra/scripts/backup-db.sh     # the way back; note the file name
pct snapshot 110 before_timescaledb                                  # second way back
pct exec 110 -- apt-get update
pct exec 110 -- apt-cache madison timescaledb-2-postgresql-16        # 2.32.1 must be listed
pct exec 110 -- apt-get install -y 'timescaledb-2-postgresql-16=2.32.1*' 'timescaledb-2-loader-postgresql-16=2.32.1*'
pct exec 110 -- systemctl restart postgresql
echo "ALTER EXTENSION timescaledb UPDATE;" | pct exec 110 -- su postgres -c "psql -X -d quantfolio"
echo "SELECT extversion FROM pg_extension WHERE extname='timescaledb';" | pct exec 110 -- su postgres -c "psql -X -At -d quantfolio"
pct exec 111 -- systemctl start quantfolio-api quantfolio-worker
```

`ALTER EXTENSION` has to be the first statement of its session (`-X`, nothing before it). Afterwards open
the app, check the Status page, and run the monthly restore test once by hand.

If `apt-cache madison` lists nothing, or `pct snapshot` is refused by the storage, stop and look first.

## Back out

With the snapshot (loses only what was written after it, and the app was stopped):

```bash
pct exec 111 -- systemctl stop quantfolio-worker quantfolio-api
pct stop 110 && pct rollback 110 before_timescaledb && pct start 110
pct exec 111 -- systemctl start quantfolio-api quantfolio-worker
```

Without it: reinstall the 2.27.1 packages on LXC 110, then restore the pre-upgrade dump as in
[backup-restore.md](backup-restore.md#restore-the-live-database) with `TS_VERSION=2.27.1` in front of
`restore-db.sh`. This path was rehearsed as a dump restore in a container, not on the server.

Delete the snapshot after a week: `pct delsnapshot 110 before_timescaledb`.
