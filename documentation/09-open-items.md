# Open items

## Decisions waiting on the owner

- **Balance $12.06** (Dec 14, 8:30 PM) after a $10 deposit. Trading result since Dec 10:
  −$17.54 on $29.60 put in.
- **Shaky-leg filter: ON since Dec 14, 1:02 PM** (`MIN_PROB=0.99`, `SHAKY_BELOW=0.98`,
  `SHAKY_EXEMPT_ABOVE=0.999`; backup `~/env.live.before-shaky-20261214` on the VM).
  Working as built, but only 3 bets in 34 windows: the remaining combos are quoted near $1.
- **Proposed: `SHAKY_BELOW=0.97`** (cutoff sweep, 11-loss-study.md): about 16% more bets
  for the same losses in the backtest. Waiting on the owner; it would take effect at the
  next start.
- **Sizing.** `BET_FRACTION=1.0` means a loss (about once a month at the current settings)
  takes most of the balance. A smaller fraction shrinks daily gains about in proportion.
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

- **Five studies (Dec 14, 12-five-studies.md): what they mean for decisions.**
  - **Keep the shaky-leg filter.** Without it, the strategy has no edge at real prices
    (−0.2% per bet).
  - The `SHAKY_BELOW=0.97` proposal holds up at real prices too: about +12.6% of a stake per
    day, against +9.2% at 98%.
  - **Don't raise `MAX_COMBO_COST` above 99¢** to get more fills.
  - **No need for distance, volatility or time-of-day rules.**
  - The backtest's old "mid + 1.35¢" price assumption overstates EV. Use the ask-product
    model (`bt/studies.py`) for future studies.
- **Bot log improvement (optional):** log the product of the legs' asks next to `fair`. That's
  the price makers actually charge, so the logged "premium" would mean something.

- **Sizing at a small balance (13-robustness.md).** From $12.06 at 100% stakes, there's about
  a 21% chance of losing everything within 90 days, even if the model is right (40% under
  adverse conditions). At `BET_FRACTION=0.25` it's about 0%, with a lower median. Owner's
  decision; nothing changed.
- **Run the prospective pricing check** after about a week of nightly runs (about 300
  windows). Pull the VM journal first, then run
  `python -m bt.prospective check <journal> prospective/model-frozen-20261214.json`.
  If T1 or T2 fails, the +1.4% per bet edge is in question.

- **Shadow trading: finish the activation** (14-shadow-trading.md). Merged and deployed Dec 14,
  11:35 PM with the hold flag on, so the bot was not restarted. Left:
  1. `make shadow-start`;
  2. `make shadow-snapshots-on` (applies at the bot's next start);
  3. after the bot has restarted on the new code, `make release-bot`. While the hold is on,
     deploys never restart the bot.
- **Filter is OFF since Dec 14, 11:38 PM** (`MIN_PROB=0.98`, `SHAKY_BELOW=0`, 25% stakes, $10
  cap, stop below $8), at the owner's request "for tonight". Decide in the morning whether to
  restore `MIN_PROB=0.99` / `SHAKY_BELOW=0.98`. The backup is
  `~/env.live.before-filteroff-20261214` on the VM. A settings change needs a bot restart.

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
