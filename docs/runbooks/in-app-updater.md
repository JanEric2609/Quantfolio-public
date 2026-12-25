# In-app updater: one-time host install

Run on the **Proxmox host** as root (app container 111, checkout `/opt/quantfolio` inside it). Prerequisite: `quantfolio-update` already installed (see `docs/deployment.md`) and PR merged and deployed once the normal way.

```bash
# 1. pull the scripts out of the app container
pct pull 111 /opt/quantfolio/infra/scripts/updater-agent.sh /usr/local/sbin/quantfolio-updater-agent
pct pull 111 /opt/quantfolio/infra/systemd/quantfolio-updater.service /etc/systemd/system/quantfolio-updater.service
pct pull 111 /opt/quantfolio/infra/systemd/quantfolio-updater.timer /etc/systemd/system/quantfolio-updater.timer
chmod 0750 /usr/local/sbin/quantfolio-updater-agent

# 2. create the hand-off folder inside the app container
pct exec 111 -- install -d -o root -g root -m 0755 /var/lib/quantfolio/updater
pct exec 111 -- install -d -o quantfolio -g quantfolio -m 0750 /var/lib/quantfolio/updater/inbox

# 3. start the timer
systemctl daemon-reload
systemctl enable --now quantfolio-updater.timer
systemctl list-timers quantfolio-updater.timer
```

Then open Settings > Status > Updates, press **Check**, and wait up to 30 seconds: it should say the preflight passed.

Note: pull the scripts again (step 1, then `systemctl daemon-reload`) after a later change to them; the app update does not update host files.

Live steps on the update screen come from `quantfolio-update`, which refreshes itself after a successful run: the first update after a change to it still shows a bar without a percentage.

Disable: `systemctl disable --now quantfolio-updater.timer`. Logs: `/var/lib/quantfolio-updater-agent/last.log`.
