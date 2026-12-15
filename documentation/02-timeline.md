# Timeline

Each step records what was asked, what was done, and any decision made.

## Setup and early incidents (Dec 9–10)

3. **Setup on Linux.** Covered the venv, `.env`, what `KALSHI_PRIVATE_KEY_PATH` is (the
   RSA key file Kalshi gives you with the API key ID), and the command to run continuously.
4. **Dashboard.** Built a web UI, modelled on the `tinkerings/lancome` project, showing
   status, balance, trades, the open position and a live log. Then:
   - health-check requests were taken out of the log, because they were clogging it;
   - Flask was added to the requirements.
5. **Incidents on the demo account:**
   - A 504 RPC error from Kalshi, which was transient.
   - An accidental Ctrl+Z suspended the bot mid-trade. The balance went from 100 to 0.27
     on demo.
   - The laptop was checked so it doesn't sleep when plugged in.
6. **First overnight emergency cash-out failed.** The sell RFQ was rejected with
   `expired`. The cause: Kalshi allows only one open RFQ per market, and the buy RFQ was
   still open. **Fix:** close the buy RFQ before the sell RFQ, and retry.
7. **Real money: $10 start.** The live API key was swapped in, and `.env.live` was
   created with its own `LOG_DIR=logs-live`.

## Cloud (Dec 10–11)

8. **Google Cloud.** Project `kalshi-bot-fe982c`, an e2-micro VM, and systemd user
   services for the bot and dashboard. The dashboard got a simple password (no auth
   service). `DRY_RUN` was explained: `true` = log what it would trade, place nothing.
9. **Public HTTPS dashboard.** Caddy + sslip.io at `https://136-108-227-134.sslip.io`.
10. **Project placement.** The project briefly went under the "blindspot" org, then was
    moved back out as a **standalone** project. Going without an org is fine.
11. **`make status / stop-check / stop / start`.** `stop` refuses mid-trade and gives the
    reason; `FORCE=1` overrides.
12. **Secrets.** These are stored as plain chmod-600 files on the VM. The owner said "oof
    not secure, we will change later" (e.g. Secret Manager). Still open.

## Backtest (Dec 11)

13. **Backtest engine.** Built in `risk-averse/backtest/` with the plan the owner approved:
    - 4 sizing strategies, starting balances of $10, $100 and $1000, and premium sweeps;
    - modelled exit failures, no look-ahead, and a chronological 60/20/20 split;
    - the live bot itself is never touched.

    The 180-day archive download was not finished. Reports were run on 69 days, on the
    10 PM–8 AM hours only, and on 7 days. See 06-backtest.md.

## Execution fixes and tiers (Dec 11)

14. **Five-point review:**
    - **Quote expiry.** 5 of 9 accepts failed `expired`. The fix: shorter competition
      wait, retrying other quotes, and safer reading of the position after an accept.
    - **Sell path.** IOC first, then RFQ for the remainder; positions are verified; tests
      were added.
    - The premium cap and fair-value logging.
15. **Bet fraction tiers.** `BET_FRACTION_TIERS`: 100% below the threshold, 50% from it.
    The owner asked whether, with the bot at $40 overnight, the next bet would be $20 so
    they could withdraw in the morning: yes.
16. **Premium tiers.** The cap was raised to 9¢ until the balance doubled, then 5¢.
    - An extra $10 was deposited, so the start became **$22.60**, and both thresholds
      moved to **$45.20**.
    - Deployed without starting. The owner started it.
17. **Dashboard "Change" baseline.** Reset to $22.60 via `logs-live/baseline.json`.

## Dec 12–13

18. **Night of Dec 11→12.**
    - The new code went from $22.60 to $29.83 over 15 wins.
    - At 9:29 AM a **false-alarm cash-out** on XRP lost most of the gain.
    - Kalshi trade data proved the drop was real: XRP finished $0.0002 inside the strike.
19. **`make start-scheduled`.** Systemd timers run the bot from 9 PM to 8 AM ET. The 8 AM
    stop never forces. See 04-cloud.md.
20. **Git.** Repo initialized and pushed to `github.com/Stevierajesh/kalshi-bot` (private).
    Secrets and logs are left out by `.gitignore`.
21. **Cash-out rules explained.** `EXIT_BELOW` was lowered from **90% to 80%**.
22. **Pre-accept re-check.** Measured at about 40 ms, but it would not have saved the XRP
    trade, because the drop happened during the maker's 5-second confirmation. The owner
    decided it's **not needed**.
23. **Premium cap:**
    - The 9¢/5¢ settings were removed from `.env.live`, reverting to 3¢.
    - Later, outside the chat, **the premium cap was removed from the code entirely**.
      `MAX_COMBO_COST = 0.99` is now the only price limit. Tests were updated, and it was
      deployed to the VM at 9:40 PM ET on Dec 12.
24. **Night of Dec 12→13.** This was the first scheduled run:
    - It went from $22.97 to $23.12.
    - There were 18 wins and 1 false-alarm cash-out on NEAR (finished $0.0002 inside the
      strike), sold at 74.9¢.
25. **This documentation folder** was written on Dec 13.
26. **Cash-out rule backtest** (Dec 13). It compared no emergency sell against more checks
    in a row, over 70 days, replayed second by second from trade prints. The current rule
    (80%, 2 checks) costs about 0.9% per bet against never selling. 15–20 checks recovers
    most of that. It also found a real loss about every 37 bets. See 10-cashout-backtest.md.
27. **New settings to match the $8,000 backtest run** (Dec 13):
    - added `MAX_STAKE` to the bot (`config.py`, `bot.py`, dashboard, README, 3 new
      tests; 28 tests pass);
    - changed the laptop's `.env.live`: `EXIT_BELOW=0.50`, `EXIT_CONFIRM_CHECKS=10`,
      `MAX_STAKE=100`; the 100% → 50% at $45.20 tiers are kept.

    **Deployed to the VM** at 4:55 PM ET on Dec 13, while the bot was stopped between
    scheduled runs. The 9 PM scheduled start loads it, so no restart was needed.
    - Backup on the VM: `~/kalshi-bot-backup-20261213-maxstake/`.
    - SHA-256 of all 7 files matched; 28 tests pass on the VM.

    **Committed** on branch `max-stake-exit-settings` as commit `69d3ad8`, together with the
    Dec 12 premium-cap removal. Merged into `main` and pushed to GitHub on Dec 13.

## Dec 13, evening

- **Dashboard live balance.** The dashboard showed $23.44 while the Kalshi app showed
  $24.04: the bot reads its balance only at each entry, so a bet that had settled since
  was missing. The dashboard now reads the live balance from Kalshi every 60s when no
  bet is open. Committed as `b16a9a8` and pushed; deployed to the VM with only the
  dashboard restarted, not the bot.

## Dec 14

- **Night of Dec 13→14:** first real loss. NEAR finished exactly on its strike;
  the balance went $44.22 → $1.94. See 07-live-results.md.
  - Logs saved as `cloud-logs/kalshi-bot-20261214-1105.txt`.
  - Checked against Kalshi itself:
    - leg results from the public market data;
    - real fill prices from `/portfolio/fills`;
    - every settlement from `/portfolio/settlements`;
    - deposits from `/portfolio/deposits`.

    This found the unexplained +$4.24 at about 4:50 AM.
- **Loss study** (`backtest/bt/loss_study.py`, 11-loss-study.md):
  - Shaky legs (dipped below 98% in the minute before entry) are 40% of legs but **85%
    of losses**.
  - Legs entered at only 98–99% are 13% of legs but 63% of losses.
  - Hour of day, weekday and volume barely matter.
  - Dropping shaky legs: 1 loss per about 230 bets instead of 44, at the same EV.

  A shaky-leg filter for the bot was offered; not built yet.
- **Documentation site.** `risk-averse/` became its own git repository
  (`github.com/Stevierajesh/kalshi-bot-docs`). `site/build.py` turns `documentation/`
  into a static site in `site/dist/`. All docs were updated with everything above.
- **Minimum-edge check explained** (built Dec 13, uncommitted, off). It would have
  skipped 26 of the night's 31 bets at a 0% minimum edge, including the NEAR loss
  (expected −0.97%). The night's average expected profit was about −0.7% per bet. The
  owner chose to fix the setup first.
- **Push-to-main deploys** (GitHub Actions + Workload Identity Federation):
  - Created `github-deploy` (VM-only permissions), pool `github` / provider
    `kalshi-bot-repo` (this repo's `main` only), and 3 repository variables.
  - Installed git on the VM and turned `~/kalshi-bot` into a git copy, after a backup.
  - `make start-scheduled` no longer copies files onto the VM.
  - Rehearsed on the laptop: a normal deploy, a safe bot restart, and a rollback.
  - First real deploy: `0fe6255`, 49 seconds, nothing restarted.

  See 04-cloud.md.
- **Shaky-leg filter built** on branch `shaky-leg-filter` (pull request #1, off by default,
  not merged). Follow-up study: 99.9%+ legs never lost, even shaky ones; 98–99% legs are
  risky even when steady. Best rule (C): 1 loss per ~372 bets instead of 44, at the same
  EV. See 11-loss-study.md.
- **Filter switched on** (meant for the 9 PM run; the owner started the bot early, at
  1:02 PM). The read-only live check at 12:44 PM
  dropped 1 of 18 legs (COPPER, 81% dip). PR #1 merged and deployed automatically
  (`e6da36c`); `.env.live` changed on the VM and the laptop. The owner left the balance at
  $1.94.
- **First afternoon with the filter** (1:02 PM → 2:29 AM): 3 bets out of 34 windows, all
  won, +$0.32; $10 deposited at 1:47 PM. Most quotes were above 99¢. Every dropped leg won;
  without the filter it would probably have made $4–7.
- **Cutoff sweep** (`backtest/bt/filter_sweep.py`): 97% beats 98% (16% more bets, same
  losses); looser cutoffs don't hold up in recent data. Median day about +3.7% at 97%,
  with a loss about once a month. See 11-loss-study.md.
- **Five historical studies** (`backtest/bt/studies.py`, 12-five-studies.md), using 1-minute
  Coinbase prices and every live quote from the VM journal:
  - **Strike distance:** losing crypto legs were a median 7.5 bp (1.2σ) from the strike,
    against 22 bp (2.9σ) for winners. None lost at 50 bp or more.
  - **Time of day:** crypto legs fail half as often at night, but weekday vs weekend matters
    more for combos. With the filter on, there's no night/day difference.
  - **Volatility:** high recent volatility goes with *fewer* failures, because the price
    already includes it. No volatility rule helps.
  - **Combos vs singles:** singles at their ask have no edge (about 0% per bet). The filtered
    combo is the only setup with a positive Kelly fraction.
  - **Execution economics:** makers price combos at the product of the legs' asks (+0.2¢),
    not at mid + 1.35¢. At real prices, the old strategy made −0.2% per bet. The live rule
    makes about +1.4% on about 7 bets a day; the 97% cutoff makes about +1.5% on 8.6 a day.
  - Fetching fresh VM logs was blocked in this session. The live data runs to Dec 14,
    10:30 AM ET.
- **Robustness studies** (13-robustness.md):
  - **Look-ahead audit:** clean on all 5 tests. For example, the candle stamped at close
    equals the final minute's trade volume in 1,794 of 1,794 markets.
  - **Uncertainty:** live rule +1.38% per bet (95% interval +0.94% to +1.83%); old strategy
    −0.17% (−0.61% to +0.27%). Legs fail together 5× more than independence predicts.
  - **Survival:** from $12 at today's 100% sizing, about 21% ruin within 90 days in the base
    case and 40% with everything adverse. At 25% stakes, about 0%.
  - **Prospective test:** the pricing model was frozen and committed
    (`backtest/prospective/model-frozen-20261214.json`). It needs about 300 new windows from
    the VM journal.

## Dec 14–15 (night)

- **Sizing decision** (owner, from the 13-robustness.md simulations):
  - `BET_FRACTION` 1.0 → **0.25**;
  - `BET_FRACTION_TIERS` removed;
  - `MAX_STAKE` 100 → **10**;
  - `STOP_BELOW_BALANCE` **8**;
  - `DRY_RUN` left to the owner (false).

  Applied to the **laptop's** `.env.live` only (backup `.env.live.before-sizing-20261214`).
  **The VM's `.env.live` was not changed:** SSH to the VM was blocked, and the shadow-trading
  brief that followed says not to modify `.env.live`. Owner to confirm.
- **Shadow trading framework built** (14-shadow-trading.md):
  - **What:** a read-only experiment worker, five frozen experiments, independent $12.06
    portfolios, dashboard tabs and mobile fixes.
  - **Where:** branch `shadow-trading`, draft PR #2. 93 tests pass.
  - **Fixture cross-checks:** the control matched rule C in 651/651 windows; z matched within
    5e-5.
  - **Status:** not merged, not deployed. Staged activation waits for the owner.
- **Merged and deployed** (11:35 PM ET):
  - `make hold-bot` was set first; PRs #2 and #3 were merged. The first deploy rolled back
    because the dashboard tests hit the VM's password; nothing restarted.
  - The VM is at `d46a8e9`. The bot was **not** restarted (still on old code until its next
    start), the dashboard was restarted, and the shadow worker is installed but not started.
- **"Recreate the $44 night?"** (11-loss-study.md): no shaky-leg setting gives that night's
  growth without its risk. The loosest still-filtered setting with similar upside,
  `MIN_PROB=0.98` and `SHAKY_BELOW=0.90`, also has a loss on about 1 night in 5. Nothing was
  changed.
- **Filter off for the night** (owner, 11:38 PM ET):
  - **Settings, on the VM and the laptop:** `MIN_PROB=0.98`, `SHAKY_BELOW=0`,
    `BET_FRACTION=0.25`, no tiers, `MAX_STAKE=10`, `STOP_BELOW_BALANCE=8`. Backup on the VM:
    `~/env.live.before-filteroff-20261214`.
  - **Restart:** the bot was stopped at a safe moment (next entry 5 min away) and started on
    `d46a8e9`. Startup log: `min_prob=0.98 bet_fraction=0.25`, max stake $10, no shaky
    filter, balance $12.06.
  - The deploy hold flag is still set.

