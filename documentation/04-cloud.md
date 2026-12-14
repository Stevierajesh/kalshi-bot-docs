# Cloud setup

## Google Cloud

| Item | Value |
|---|---|
| Project | `kalshi-bot-fe982c`, standalone, with its own billing (no organization) |
| VM | `kalshi-bot`, e2-micro, `us-east1-b`, Debian 12 |
| Static IP | 136.108.227.134 (`kalshi-bot-ip`) |
| Firewall | `kalshi-https`: tcp 80 and 443, applies to VMs tagged `kalshi-https` |
| Bot folder on VM | `~/kalshi-bot` (laptop copy is the source; deployed by copying files) |
| Live logs on VM | `~/kalshi-bot/logs-live/` (`status.json`, `events.jsonl`, `cycles.csv`, `baseline.json`) |

## Services (systemd **user** services, with linger enabled)

- `kalshi-bot`: runs `bot.py` with `ENV_FILE=.env.live`, `Restart=on-failure`.
  - A clean stop (via `make stop`, the schedule, or a deliberate bot exit) stays stopped.
  - **While the schedule is on, it does not start at boot** (it's disabled).
- `kalshi-dashboard`: runs `dashboard.py --no-browser`, `Restart=always`.
- `kalshi-sched-start.timer` / `kalshi-sched-stop.timer`: the nightly schedule (below).

## Dashboard

- **Address:** `https://136-108-227-134.sslip.io`. Caddy (Debian package 2.6.2) gets the
  HTTPS certificate and proxies to `127.0.0.1:8601`.
- **Login:** basic auth, any username. The password is in `~/kalshi-bot/.env.dashboard`
  (`DASHBOARD_PASSWORD`). `dashboard.py` refuses to listen on a public host without a password.
- **"Change" card:** measured from `logs-live/baseline.json`
  (`{"balance": 22.6, "since": "2026-12-12T01:52:35Z"}`).
- **Balance:** every 60s the dashboard reads Kalshi's live balance (GET only, with the
  key from the bot's env file) and shows it when it's newer than the bot's reading.
  While a bet is open it shows the bot's figure, because Kalshi's cash then leaves out the
  stake. `DASHBOARD_BALANCE_SECONDS` in `.env.dashboard` sets the interval; 0 turns it off.
  - Added Dec 13; the old file is backed up on the VM at `~/dashboard.py.before-live-balance`.

## Make commands (run from `kalshi-bot/` on the laptop)

| Command | What it does |
|---|---|
| `make status` | Bot state, next entry, balance, and the next scheduled start/stop |
| `make stop-check` | Says whether stopping now is safe. Stops nothing. |
| `make stop` | Stops the bot. Refused (with the reason) while scanning, buying, monitoring or cashing out, or within 60s of an entry. |
| `make stop FORCE=1` | Stops anyway. An open position is then not watched. |
| `make start` | Starts it now |
| `make start-scheduled` | Runs the bot every night 9:00 PM–8:00 AM ET (`SCHED_START=` / `SCHED_STOP=` to change) |
| `make stop-scheduled` | Removes the schedule and turns start-at-boot back on. Leaves the bot as it is. |

All of these SSH into the VM with `gcloud compute ssh` and run `deploy/cloud_ctl.py`
there. `start-scheduled` first copies `cloud_ctl.py` to the VM, because the timers run it
from disk.

## Nightly schedule

- **9:00 PM ET:** `kalshi-sched-start` starts the bot, unless it's already running.
  - It also fires 1 minute after boot, but only starts the bot inside the hours.
  - Enabling the schedule inside the hours starts the bot right away.
- **8:00 AM ET:** `kalshi-sched-stop` waits for a safe moment, using the same check as
  `make stop`, then stops the bot.
  - It never forces. If no safe moment comes in 55 minutes, it leaves the bot running and
    logs an error.
- **Logs:** `journalctl --user -u kalshi-sched-start -u kalshi-sched-stop`.
- **Daylight saving:** handled, because the timers use `America/New_York`.
- **Laptop:** not needed once the schedule is on. Only the VM must be up and billing active.
- **First scheduled night (Dec 12→13):**
  - enabled at 9:47 PM ET, so the bot started right away;
  - stopped cleanly at exactly 8:00:00 AM.

## Pulling logs

```bash
gcloud compute ssh kalshi-bot --zone=us-east1-b --project=kalshi-bot-fe982c \
  --command 'journalctl --user -u kalshi-bot -u kalshi-sched-start -u kalshi-sched-stop --no-pager -o short-iso' \
  > ../cloud-logs/kalshi-bot-$(date +%Y%m%d-%H%M).txt
```

## Deploying code

Copy the changed files with `gcloud compute scp`. File copies need `--scp-flag`, not
`--ssh-flag`. Then check the SHA-256 of each file on both sides. Restart the bot only with
the owner's OK, and between windows.

**Backups:**
- `~/kalshi-bot-backup-20261212-0145/` on the VM (before the Dec 12 deploy);
- `~/env.live.before-premium-removal` on the VM.

## Security to-do

The Kalshi key, `.env.live` and `.env.dashboard` are plain files (chmod 600) on the VM.
The plan is to move them to Secret Manager or similar later.
