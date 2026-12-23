# If the owner is unavailable

For whoever looks after Quantfolio meanwhile. Names, passwords and addresses are **not** in this file;
they are on the owner's private sheet and in their password manager.

**Nothing here can move money.** Bank and broker connections are read-only and all trading is paper.
Doing nothing is safe: the worst case is that the app stops updating. Banks and brokers keep their own
records, so no money or holding depends on this app.

| Question | Answer |
|---|---|
| Where does it run? | A Proxmox server at home: database (container 110), app (111), local AI model (112), web (113). |
| Is it working? | Open the app, then Control Center → Status. A Telegram message arrives when something is wrong, and an "all fine" line on Mondays. |
| It is down | Restart the server, or in the Proxmox web page start containers 110, 111, 113, 112 in that order. Wait 5 minutes. |
| Still down | [rollback.md](rollback.md), [incident-llm-down.md](incident-llm-down.md) (the AI model is optional). |
| Where are the backups? | Nightly on the app container, nightly container snapshots on the backup server, and an encrypted copy on the owner's PC. [backup-restore.md](backup-restore.md) |
| What is needed to restore? | The passphrase of the encrypted copy and the app's `ENCRYPTION_KEY`. Without that key the stored bank and broker logins are lost (they can be typed in again). |
| Should I update it? | No. Leave it alone unless something is broken. |
| Family accounts | Family members keep their own logins. If the app is gone, their bank's own app shows everything. |
| How to switch it off | Shut the server down from the Proxmox web page. Nothing else needs cancelling. |
| Who can help | See the private sheet. |

## The private sheet (keep on paper or in the password manager, never in the repository)

- Where the server is, and the Proxmox login.
- Where the password manager's emergency access is.
- Backup passphrase and `ENCRYPTION_KEY`.
- Who to ask for technical help, and their contact.
- Which paid services to cancel (domain, data subscriptions).
