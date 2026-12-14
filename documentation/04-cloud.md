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
there. The timers run the VM's own copy, `~/kalshi-bot/deploy/cloud_ctl.py`, which is kept
current by push-to-main deploys. `start-scheduled` no longer copies anything (it did before
Dec 14).

## Nightly schedule

**How it works: it runs on the VM, not in Google Cloud.**
- No Google Cloud scheduling service is involved (no Cloud Scheduler). The VM runs 24/7,
  which is what's billed.
- On the VM, Linux's built-in scheduler (systemd) has two **timers** that
  `make start-scheduled` created:
  - `kalshi-sched-start.timer` fires at 9:00 PM ET and starts the `kalshi-bot` service;
  - `kalshi-sched-stop.timer` fires at 8:00 AM ET and stops it at a safe moment.
- **Where they live:** small unit files in `~/.config/systemd/user/` on the VM
  (`kalshi-sched-*.timer` and `.service`). They run `~/kalshi-bot/deploy/cloud_ctl.py`,
  which deploys keep up to date.
- **The dashboard** is a separate service that runs all the time and isn't scheduled.
- **The laptop plays no part.** The schedule only breaks if the VM is stopped or billing lapses.
- **Commands:** `make status` shows the next start and stop. `make stop-scheduled` turns
  the schedule off.

**Details:**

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

## Deploying code: push to main (since Dec 14)

**Pushing to `main` on GitHub deploys to the VM** (`kalshi-bot/.github/workflows/deploy.yml`).
Don't copy files onto the VM by hand: `~/kalshi-bot` is now a git copy, and local edits there
block deploys.

1. **Tests run on GitHub** for every push and pull request. A failure stops the deploy.
2. **GitHub signs in to Google Cloud** with Workload Identity Federation. There is no
   stored key. Only `Stevierajesh/kalshi-bot` on `main` is trusted, and the service account
   `github-deploy` can manage only the `kalshi-bot` VM.
3. **A temporary SSH key** (expires after 15 minutes) goes on the VM and is removed
   afterwards. The VM's host key is pinned in the repository variable `VM_HOST_KEY`.
4. **The commit is git-pushed into `~/kalshi-bot`.** `.env*`, `*.pem`, `logs-live/` and
   `venv/` are ignored and never touched.
5. **`cloud_ctl.py deploy <sha>`:**
   - re-runs the tests on the VM and checks that `.env.live` loads; if either fails, it
     **rolls back** and restarts nothing;
   - installs changed requirements and service files;
   - restarts the dashboard if its files changed;
   - restarts the bot only if bot files changed, at a **safe moment** (waiting up to 14
     minutes; otherwise it warns and the bot picks up the new code at its next start).

**Records and fixes:**
- Each run's log is in the repository's Actions tab. The last good commit is in
  `~/.kalshi-deploy-last` on the VM.
- **Roll back:** `git revert` the bad commit and push.
- **Run it again:** "Run workflow" on the Actions page.
- **First deploy:** commit `0fe6255` on Dec 14, 49 seconds. Nothing restarted, because no
  bot or dashboard code changed.
- **Backup** of the VM folder from before git: `~/kalshi-bot-backup-20261214-pregit/`.
- **Full setup details** (IAM roles, pool, provider, variables) are in
  `kalshi-bot/deploy/GOOGLE_CLOUD.md`.

## Security to-do

The Kalshi key, `.env.live` and `.env.dashboard` are plain files (chmod 600) on the VM.
The plan is to move them to Secret Manager or similar later.
