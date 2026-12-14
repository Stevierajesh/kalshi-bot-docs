# Open items

## Decisions waiting on the owner

- **Balance is $1.94 after the Dec 14 loss.** The schedule still starts the bot at 9 PM
  every night, and it keeps betting at about the $1 minimum. `make stop-scheduled`
  pauses it. Deposit or pause before changing settings.
- **Shaky-leg filter: ON from the Dec 14 9 PM run** (PR #1 merged, deployed as `e6da36c`;
  `.env.live` now has `MIN_PROB=0.99`, `SHAKY_BELOW=0.98`, `SHAKY_EXEMPT_ABOVE=0.999`).
  **Check the first night:**
  - the startup log line `shaky-leg filter: drop legs below 98.0% within 60s before entry`;
  - a `watched N markets for 60s before entry` line each window;
  - `shaky ...: dropped` lines;
  - how many bets it still takes.

  Backups of the old `.env.live`: `~/env.live.before-shaky-20261214` on the VM.
  Background below (11-loss-study.md).
  - Drop legs whose price dipped below 98% in the minute before entry, optionally with
    `MIN_PROB=0.99`.
  - Backtest: 1 loss per about 230 bets instead of 44, with the same EV per bet, and about
    half the bets.
  - **Not built.** The bot would need each leg's prices from :13:00, either by watching
    from then or by reading 1-minute candles at :14:00. Offered; waiting on the owner.
- **Unexplained +$4.24 on Dec 14** (between 4:45 and 4:59 AM ET). No settlement, fill or
  deposit matches it. Check the activity history in the Kalshi app.

- **Cash-out rule.** Both live cash-outs were false alarms (see 07-live-results.md). The
  options are:
  - keep it at 80%;
  - require more checks in a row (`EXIT_CONFIRM_CHECKS`, e.g. 5–10);
  - lower it further;
  - disable it (`EXIT_BELOW=0`).

  **Backtested Dec 13** (10-cashout-backtest.md):
  - no emergency sell was best or tied-best;
  - the current 80% / 2 checks was about 0.9% per bet worse;
  - 15–20 checks was close to no sell.

  Before removing it, think about sizing. Real losses came about every 37 bets, and
  without the sell each one loses the whole stake.
- **Premium cap.** It's gone from the code; any quote up to 99¢ is accepted. Watch the
  premiums in the log (`best_premium`, and fill price minus fair). If fills drift above
  about 3–4¢, consider restoring a cap. The backtest says every cent of premium costs
  about 0.7% of EV per bet.
  - **They drifted on Dec 13→14** (a weekday night): median about 5¢, up to 8.6¢, compared
    with about 1¢ on weekend nights.

## Code and ops

- **Minimum-edge check: built, not deployed, not committed** (Dec 13; see
  10-cashout-backtest.md). It's off unless `WIN_RATE_BY_FAIR` is set. The owner decides
  the `MIN_EDGE` level.
- **Ruin risk with 100% stakes:** the compounded backtest from $23.44 fell below $5 within
  7 nights in about half of the resampled paths. Consider staking less than 100% below
  $45.20.

- ~~Check the first night with the new settings~~ **Checked Dec 14:** the startup log
  shows `max stake per bet: $100.00`, and every monitoring line says `exit below 50% (10
  checks in a row)`.
- **Laptop vs VM:** the VM has older copies of `Makefile`, `deploy/GOOGLE_CLOUD.md` and no
  `.gitignore`. The VM doesn't use these files, so nothing breaks.

- **Uncommitted schedule commands:** the scheduling (`Makefile`, `deploy/cloud_ctl.py`,
  `GOOGLE_CLOUD.md`) is in the first commit. It is also on the VM, because
  `start-scheduled` copied `cloud_ctl.py` there.
- **Misleading cash-out log line:** it prints the quote's price at accept time, not the
  real fill price (0.521 logged vs 0.749 actual on Dec 13). A fix would read
  `/portfolio/fills` after a sale. Not done yet.
- **Secrets on the VM** are plain chmod-600 files. Move them to Secret Manager or similar.
- **Sizing:** the backtest shows a real loss about every second night at the live pace, and all-in sizing went bust in every compounded run. Consider a smaller stake per bet.
- **Backtest download:** the 180-day archive is incomplete (about 77 days).
  Resume with `make fetch DAYS=180`.
- ~~Dashboard balance lags~~ **Fixed Dec 13:** the dashboard reads Kalshi's live balance
  every 60s when no bet is open (commit `b16a9a8`, deployed).

- ~~Deploys are manual~~ **Done Dec 14: a push to `main` deploys through GitHub Actions**
  (04-cloud.md). It was built to the plan below:
  - Workload Identity Federation for auth (no key in GitHub).
  - The VM becomes a git checkout; secrets stay on the VM only.
  - Push to `main` → tests → `git pull` on the VM.
  - Restart the dashboard right away. Let the bot pick up the code at the 9 PM scheduled
    start, or restart it only at a safe moment (the `make stop` check).
  - Work on branches and merge to `main` only what should go live. **Pushing to `main`
    now trades real money with the new code.** Use a branch and a pull request for anything
    not ready (pull requests are tested, never deployed).
- **Minimum-edge check is still uncommitted** in the laptop's `kalshi-bot` working tree
  (`bot.py`, `config.py`, `telemetry.py`, `static/app.js`, `README.md`,
  `tests/test_execution.py`). The owner declined it for now (Dec 14). If it's committed to
  `main`, it deploys but stays off until `WIN_RATE_BY_FAIR` is set in `.env.live`.
- **GitHub Actions warns that Node 20 is deprecated** for `checkout@v4`, `setup-python@v5`
  and the two `google-github-actions` steps. They still run. Bump the versions sometime.

## Things to watch each morning

1. Pull the logs (see 04-cloud.md) and check:
   - executed / no-quote / cancelled / error counts;
   - every `EXIT TRIGGER`;
   - any `CASH-OUT INCOMPLETE`;
   - any `ERROR`.
2. For a cash-out, check the leg's result and Kalshi's trades for that minute, to see
   whether it was a real loss or a false alarm.
3. Check that the 8 AM stop logged "safe moment, stopping".
4. The bet size halves once the balance reaches **$45.20**. That's the point to withdraw.
