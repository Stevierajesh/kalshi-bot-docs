# risk-averse: project documentation

These notes record what was built, decided, fixed and learned while working on the
Kalshi 15-minute combo bot with Claude Code (Dec 2026). Read them before changing the
bot or the cloud setup.

| File | What's in it |
|---|---|
| [01-overview.md](01-overview.md) | What the bot does, the strategy, how the folders are laid out |
| [02-timeline.md](02-timeline.md) | What was done, in order, and the decisions made along the way |
| [03-configuration.md](03-configuration.md) | Live settings now, and the history of every settings change |
| [04-cloud.md](04-cloud.md) | Google Cloud VM, dashboard, HTTPS, make commands, nightly schedule |
| [05-execution-and-bugs.md](05-execution-and-bugs.md) | How buying and cash-outs work, and every bug found and fixed |
| [06-backtest.md](06-backtest.md) | The historical backtest engine and what it found |
| [07-live-results.md](07-live-results.md) | Every live run, night by night, including the cash-outs |
| [08-kalshi-api-notes.md](08-kalshi-api-notes.md) | Kalshi API behaviour learned the hard way |
| [09-open-items.md](09-open-items.md) | Known issues, to-dos and things to watch |
| [10-cashout-backtest.md](10-cashout-backtest.md) | 70-day backtest: no emergency sell vs more confirmation checks |
| [11-loss-study.md](11-loss-study.md) | What causes losses: shaky legs, entry price, leg count (Dec 14) |
| [12-five-studies.md](12-five-studies.md) | Strike distance, time of day, volatility, combos vs singles, execution economics (Dec 14) |
| [13-robustness.md](13-robustness.md) | Look-ahead audit, uncertainty, bankroll survival, prospective pricing test (Dec 14) |
| [14-shadow-trading.md](14-shadow-trading.md) | Cloud shadow experiments: architecture, safety, dashboards, deployment (Dec 15) |

## Ground rules for working on this project

- **Never stop or restart the live bot or dashboard without asking the owner first.**
  That applies on the laptop and on the cloud VM. Use `make stop`, which refuses to stop
  mid-trade, never `pkill`.
- **Never commit or paste secrets.** That means the `.env*` files, `*.pem` keys and the
  dashboard password. To see the dashboard password, run `grep DASHBOARD_PASSWORD .env.dashboard`.
- The owner flips `DRY_RUN` and starts real trading themselves.
- Don't deploy code to the VM until the owner says to.
- The backtest must never touch the live bot or the cloud server.

## Where things are

```
risk-averse/         git: github.com/Stevierajesh/kalshi-bot-docs (docs, backtest code, site)
  kalshi-bot/        the bot + dashboard, its own repo (github.com/Stevierajesh/kalshi-bot, private)
  kalshi-bot-shadow/ git worktree of kalshi-bot on branch shadow-trading (PR #2, not merged)
  backtest/          historical backtest engine (data and reports are not in git)
  cloud-logs/        journal dumps from the cloud VM, one file per pull (not in git)
  documentation/     these notes (the source of the site)
  site/              build.py turns documentation/ into a static site in site/dist/
  kalshi-bot-backup-20261211-2022/   copy of the bot before the quote-expiry fix
```

To rebuild the site after editing a note, run `python3 site/build.py`. To preview it,
run `python3 -m http.server 8000 --directory site/dist`.
