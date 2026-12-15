# Shadow trading: prospective experiments in the cloud (Dec 14–15)

**Goal:** test whether the historical findings hold on new, unseen market data, without
risking more money.
- Experimental strategies run on the **same live windows** as production, on the cloud VM.
  Your laptop can stay off.
- Each experiment has its own dashboard tab, plus one tab that compares them all.

**Status (Dec 14, 11:35 PM ET):** merged and deployed on the owner's go-ahead.
- **PRs:** [#2](https://github.com/Stevierajesh/kalshi-bot/pull/2) and
  [#3](https://github.com/Stevierajesh/kalshi-bot/pull/3), which fixed the tests to ignore the
  VM's dashboard password. The first deploy rolled back on that, and nothing restarted.
- **VM:** at `d46a8e9`. `make hold-bot` was set first, so **the bot was not restarted**: it
  keeps running the old code until its next start (the 9 PM timer).
- **Dashboard:** restarted with the new tabs.
- **Still to do:** steps 2–3 (`make shadow-start`, `make shadow-snapshots-on`), then
  `make release-bot` after the bot has restarted on the new code.

## Safety: why a shadow strategy can't trade

| Layer | What it does |
|---|---|
| Separate process | The worker is its own systemd service (`kalshi-shadow`). It is not part of the bot; the bot never imports it. |
| No credentials | Its environment has no Kalshi key variables (`ENV_FILE=/dev/null`). systemd makes the key files, the `.env*` files, `~/.ssh` and the gcloud config **inaccessible** to it. |
| Fail closed | At start, `shadow/guard.py` refuses to run if it can see any credential or read any key or env file. It also replaces the signed client class with one that raises. |
| Read-only client | All network access goes through `shadow/public_api.py`: GET only, no bodies or auth headers, and a whitelist of public market-data paths. Any POST, `/portfolio`, RFQ or order path raises before a request is sent. |
| No new RFQs | Experiments never ask makers for quotes. They reuse production's quotes, but only for an identical combo, and otherwise use the frozen model. |
| Code checks | Tests scan the shadow package for trading calls (`create_rfq`, `accept_quote`, `create_order`, transfers…) and for imports of the signed client. The dashboard has only GET routes. |
| Production untouched | The bot's only new code is a non-blocking publisher (`shadow_publish.py`). It is off unless `SHADOW_SNAPSHOT_DIR` is set, writes from a background thread, drops a snapshot rather than wait, and catches every error. A test confirms production makes **identical** exchange calls with it on and off. |

`.env.live` and every production trading setting are unchanged. DRY_RUN plays no part in
the isolation.

## Architecture and data flow

```
            Google Cloud VM (e2-micro, existing)                              public internet
 ┌──────────────────────────────────────────────────────────────────────┐
 │ kalshi-bot.service  (REAL MONEY, unchanged behaviour)                 │  signed API  ─► Kalshi
 │   scan + watch ─► decide ─► RFQ/buy ─► monitor ─► finish              │
 │        │ shadow_publish.decision()          │ shadow_publish.outcome()│
 │        ▼  (queue, background thread, never blocks)                    │
 │   ~/kalshi-shadow/inbox/<window>.decision.json  .outcome.json         │
 │                                                                       │
 │ kalshi-shadow.service  (no keys, sandboxed, Nice 10, 250 MB cap)      │  public GET ─► Kalshi
 │   observer thread  ─ one immutable SNAPSHOT per window ───────────────│  public GET ─► Coinbase
 │     production snapshot (paired) │ passive scan when the bot is off   │
 │     + Coinbase spot (candles before decision time) + collections      │
 │     └─► every experiment's DECISION (legs kept / rejected and why)     │
 │   reconciler thread (every 30 s)                                      │
 │     EXECUTION (quote provenance, simulated fill) ─► SETTLEMENT        │
 │     (public results) ─► PORTFOLIO steps ─► health, reports, backups   │
 │        ▼                                                              │
 │   ~/kalshi-shadow/shadow.db  (SQLite WAL, append-only tables)         │
 │                                                                       │
 │ kalshi-dashboard.service  (read-only)                                 │
 │   /api/overview … (production, unchanged)   /api/shadow/* (mode=ro)   │
 │        ▼  Caddy HTTPS + password (unchanged)                          │
 └──────────────────────────────────────────────────────────────────────┘
              ▼
   browser: Production (LIVE) | Shadow Control | 97% | 2σ | 3σ | Min edge | Comparison
```

- **Paired windows** use production's own snapshot: exactly what production saw at entry.
- **Passive windows** are collected when the bot isn't running (8 AM–9 PM ET). The worker
  then makes its own read-only scan with the bot's scan rules, watching every 2 s instead of
  every 1 s.
  - They are stored with `source = passive` and **always reported separately**.
- **While production is trading,** the worker makes no Kalshi calls from 70 s before to
  20 s after each entry.

## Experiments (frozen in `shadow/experiments.json`)

| Tab | Id | Rule | Why |
|---|---|---|---|
| Shadow Control (98%) | `control-98` | `MIN_PROB` 0.99, drop legs under 99.9% that dipped below 98% in the minute before entry | Production's rule C. A fixed baseline even if production changes |
| Relaxed Stability (97%) | `relaxed-97` | As control, dip line 97% | Cutoff sweep (11-loss-study.md) |
| Strike Distance (2σ) | `distance-2s` | Control + drop crypto legs under 2σ from the strike | Study 1 (12-five-studies.md) |
| Strike Distance (3σ) | `distance-3s` | Same, 3σ | Study 1 |
| Minimum Expected Edge | `min-edge-0` | Control legs; take a quote only if `win_rate(fair) / (cost + fee) − 1 ≥ 0` | The uncommitted Dec 13 check (10-cashout-backtest.md) |

- **Each experiment has:** an id, name, description, version, config hash, and a start time
  (when the worker first registers it).
- **Config hash:** covers the parameters, the pricing model's sha256 and the portfolio
  rules.
- **Changing a rule means a new version:** a new hash and a new experiment, never an edited
  one.

**Feature definitions** are the historical studies' exact ones (`shadow/features.py`):
- **Distance:** `sign × ln(spot / strike)` in bp, divided by the stdev of the 60 one-minute
  returns before entry.
- **Spot at entry:** the Coinbase candle that starts before the decision time, if no more
  than 180 s old.
- **Missing or stale spot,** and non-crypto legs: z is empty and the leg is **kept**, as in
  the study. The reason is recorded.

**Experiment D limitation.**
- **The win-rate table is frozen as found:**
  `0:0.9584, 0.90:0.9707, 0.92:0.9719, 0.94:0.9748, 0.96:0.9818, 0.97:0.985, 0.98:0.9919, 0.99:0.999`,
  with `MIN_EDGE = 0`.
- **It was fitted on unfiltered 98%+ combos** (70 days, all hours) and keyed on the mid-price
  fair value.
- **Most rule C combos have a fair value of 0.99 or more,** which all share one bucket
  (99.9%). So D mostly behaves like the control, with a slightly lower price ceiling.
- **D also inherits the bot's fee formula,** which isn't rounded. The simulated P&L does use
  rounded fees.

We report this instead of refitting.

## Quotes and execution realism (`shadow/pricing.py`)

| Provenance | When | Strength |
|---|---|---|
| `observed_identical_combo` | Production quoted **exactly** this combo (same tickers and sides) in this window | Real quote. Reused only if the portfolio's stake ≤ production's RFQ size |
| `observed_book_ask` | A single leg, priced at its ask in the snapshot | Real price; depth unknown |
| `estimated_ask_product` | Anything else: product of the legs' asks + a residual from the frozen Dec 14 model | **Estimate, not proof of execution** |
| `none` | No legs selected | — |

- **Fills:** a quote above 99¢ means no bet. A fill succeeds with the model's 94.3% rate.
- **Random draws:** both draws (residual and fill) are seeded by the window id and the model
  hash. Every experiment and portfolio shares them, so comparisons use common random numbers
  and replays are exact.
- **Real vs hypothetical:** hypothetical fills are never counted as executed trades. Only
  production's own fills are "actual".
- **The pricing model** is a byte-identical copy of
  `backtest/prospective/model-frozen-20261214.json` (sha256 `f72ad621…`), and a test checks
  it. `bt.prospective check` and its criteria are unchanged.
- **Production's bot logs** now also include `quote_prices` (every quote seen). The parser
  for the prospective check still reads them; a test covers this.

## Virtual portfolios (`shadow/portfolio.py`)

Every experiment has five independent portfolios, each starting at **$12.06** and never
synced to the real account:
- 10%, 25%, 50% and 100% of the balance;
- the production tiered rule (100% below $45.20, 50% above).

All of them cap stakes at $100.

- **Stake:** `min(balance × fraction, $100)`, rounded down to the cent.
- **Contracts:** whole contracts only (`floor(stake / price)`), reduced until the cost plus
  fee fits the balance. Production's real combo fills are fractional, so this is slightly
  conservative.
- **Fee:** `0.07 × C × P × (1 − P)`, rounded **up** to the cent per order.
- **No bet** below a $1 stake or one contract. **Operational ruin** is when the balance can no
  longer fund a minimum order. It is permanent.
- **Settlement:** a win pays $1 a contract, a loss pays nothing, a void refunds the cost.
  Bets are held to settlement; the production cash-out isn't simulated.
- **Order of windows:** a portfolio waits at the first unsettled bet. Steps are a pure
  function of the stored records, so replays give the same result and nothing is ever
  duplicated.

The sizing picker on the dashboard only chooses **which portfolio to show**. It changes
nothing.

## Storage (`~/kalshi-shadow/`, separate from the bot's folders)

| Path | Contents |
|---|---|
| `shadow.db` | SQLite (WAL). Tables: `experiments`, `snapshots` (zlib JSON + sha256), `prod_outcomes`, `decisions`, `executions`, `leg_results`, `settlements`, `portfolio_steps`, `health` |
| `inbox/` | Files from the bot; processed ones go to `inbox/done/`, kept 14 days |
| `reports/` | `report-production.{md,json}`, `report-passive.{md,json}`, rewritten every 15 min |
| `backups/` | Daily consistent copy (sqlite online backup), newest 30 kept; `make shadow-backup` on demand |

- **Append-only:** triggers abort any UPDATE or DELETE on the record tables. Every insert is
  `INSERT OR IGNORE` on a natural key, so a window or settlement can't be stored twice.
- **Restart-safe:** decisions are stored immediately. Executions and settlements are added
  later, and a restart just resumes.
- **Missing data:**
  - a production snapshot that never arrives is logged in `health`;
  - snapshots missed while the worker was down are recovered from the inbox for up to 6 h,
    with spot candles filtered to before the decision;
  - a void leg means the combo is void;
  - an unresolved leg after 48 h means void, flagged `unresolved_timeout`;
  - a lost leg settles the combo at once.
- **Backup:** daily on the VM. `make shadow-export` downloads a copy. Restore with
  `make shadow-restore FILE=...`, which keeps the current file as `.before-restore-…`.

## Dashboard

Top-level tabs: **Production (LIVE)**, one per experiment, and **Experiment Comparison**.
New experiments appear automatically.

- **Production (LIVE):** unchanged, real money only. The other tabs never feed into it.
- **Experiment tabs:** every page carries a **SHADOW / SIMULATED** banner. Each tab shows:
  - worker health, with stale flags;
  - windows, eligible windows, trades, win and failure rates with 95% intervals;
  - return per trade, balance and drawdown for the chosen portfolio;
  - the latest window: legs with chance, ask, low, distance, σ and spot status; rejected legs
    with reasons; quote and provenance; execution status; settlement countdown;
  - bankroll, P&L and drawdown charts;
  - all portfolios, the window history with raw details, and an activity feed.
- **Comparison tab:**
  - **Filters:** source (paired / passive / all), portfolio, and date range.
  - **Production card:** marked REAL MONEY and kept separate.
  - **Comparison table:** windows, eligible, average legs, trades, win rate, failures,
    failure rate (CI), return per trade, P&L, max drawdown, balance, quote provenance and
    completeness.
  - **Charts:** overlaid bankroll, P&L and drawdown; failure rates with CIs; trades per day;
    observed vs estimated price; legs rejected vs the control.
  - **Matched-window table:** losses prevented by filtering vs avoided by not trading, shared
    failures, wins rejected, extra opportunities, new failures.
  - **Also:** adverse selection, and an on-demand research report.
- **Phones:** the layout works on narrow screens. The production windows table becomes one
  card per window, and raw trade JSON, tickers and tables wrap or scroll inside their panel.

It refreshes automatically (production every 2 s, experiments every 10 s), and remembers the
selected tab and portfolio. HTTPS and the password are unchanged. There is no control that
trades or changes a setting.

## Reports

```bash
make shadow-report                     # from the laptop: Markdown from the VM's data
python -m shadow.report --source passive --from 2026-12-15 --out /tmp/r   # on the VM
```

**What reports show:**
- observed, eligible and skipped windows;
- observed quote frequency and estimated execution frequency;
- leg and combo failure rates with Wilson 95% intervals and sample sizes;
- observed and estimated returns, shown separately;
- portfolios: balance, drawdown, ruin;
- the paired comparison with the control;
- adverse selection: failure rate of all qualifying combos vs those with an acceptable
  observed quote vs those production actually filled.

**Rules the reports follow:**
- Zero failures is reported with its upper bound, never as zero risk.
- The day-block bootstrap is used once there are 10+ days of trades; below that, the
  interval is reported as insufficient.
- Below 300 settled trades, the sample is flagged "insufficient for conclusions".

### Sample report (historical fixture, NOT prospective evidence)

`backtest/bt/shadow_fixture.py` replays 7 historical days (651 windows to Dec 13) through the
framework. This checks the pipeline; it isn't new evidence.

**Cross-checks against the studies:**
- the shadow control picked **exactly** the study's rule C legs in **651 of 651** windows;
- the strike-distance z matched the study's to within **0.00005** over 3,033 legs (rounding).

| Experiment (fixture) | Eligible | Hyp. trades | Failures (95% CI) | Return/trade | 25% portfolio | 100% portfolio |
|---|---|---|---|---|---|---|
| Control (98%) | 622 | 34 | 0 (0–10.2%) | +1.24% | $13.08 | $18.01 |
| Relaxed (97%) | 627 | 39 | 0 (0–9.0%) | +1.28% | $13.28 | $19.39 |
| Distance 2σ | 616 | 34 | 0 (0–10.2%) | +1.20% | $13.04 | $17.79 |
| Distance 3σ | 564 | 29 | 0 (0–11.7%) | +1.21% | $12.91 | $16.80 |
| Min edge 0% | 622 | 21 | 0 (0–15.5%) | +1.28% | $12.72 | $15.56 |

**Notes on the fixture run:**
- All fixture prices are model estimates; there are no production quotes in this data.
- Bets happened in about 5% of windows, consistent with the study's 8%.
- **Paired with the control:**
  - 97% added 6 opportunities and rejected 1 control win;
  - 3σ changed the combo in 486 windows and rejected 8 wins.
- 2 of 617 qualifying control combos lost, but neither was a hypothetical trade: both were
  priced above 99¢.

The full sample is in `backtest/out/shadow-fixture/sample-report.md` and is regenerated by
the script.

## Tests (actual results)

`python -B -m unittest discover -s tests` in `kalshi-bot` (branch `shadow-trading`):
**93 tests, all pass** (the 40 existing + 53 new).

**What the new tests check:**
- **No trading or credentials:**
  - exchange mutation methods and paths are refused before any request;
  - no trading calls or signed-client imports in the shadow package;
  - the dashboard has GET routes only;
  - credentials in the env, or readable key files, stop the worker;
  - the signed client is disabled in the shadow process;
  - the service file hides the secrets.
- **Same decisions and data:**
  - control selection equals production's own functions on the same snapshot;
  - evaluation never changes the bot's config;
  - every experiment receives the byte-identical stored snapshot;
  - experiments can't change each other;
  - snapshot and decision records can't be updated or deleted;
  - one failing experiment doesn't stop the others.
- **No look-ahead:**
  - future candles are ignored;
  - stale or missing spot gives z = None with a recorded reason, and the leg is kept;
  - snapshots store only candles from before the decision.
- **Quotes:** never reused for a different combo or side, and not above the RFQ size. Random
  draws are common across experiments. The frozen model's hash is checked.
- **Portfolios:**
  - fee rounding and whole contracts;
  - minimum order and ruin;
  - independent portfolios;
  - waiting at an unsettled bet;
  - void refunds.
- **Settlement:**
  - idempotent across restarts and duplicate windows;
  - unresolved legs time out as void after 48 h;
  - a lost leg settles at once;
  - production windows wait for production's outcome.
- **Production:**
  - **identical exchange calls with snapshots on and off** (a full buy cycle against the fake
    exchange);
  - nothing is written when the publisher is off;
  - publishing never blocks or raises, even with an unwritable folder or bad input;
  - the bot never imports the shadow package.
- **Prospective check:** the `result:` log line still parses for `bt.prospective`, and the
  quote and leg log lines are unchanged.
- **Dashboard:**
  - an experiment endpoint returns only that experiment;
  - real and simulated data are labelled apart, with no shadow data in production's API;
  - POST is refused, and reads don't touch the database file;
  - a missing database is handled gracefully.
- **Deploys:** shadow-only changes never restart the bot; bot changes respect the hold flag.

**Also checked by hand:**
- the worker boots, passes the guard, and writes health and reports;
- a live passive scan from the laptop: 21 markets, 9 spot series, 4 collections, 30 public
  calls per window.

## Cloud resources and cost

The VM couldn't be inspected from this session; its access was blocked. These are estimates
from the laptop, plus a command to check (`make shadow-status` prints disk, memory and load).

| Resource | Estimate | e2-micro (1 GB RAM, 2 shared vCPU, 10 GB disk) |
|---|---|---|
| Memory | Worker about 45 MB RSS (measured: 42 MB), capped at 250 MB | Fits beside the bot, dashboard and Caddy |
| CPU | A few seconds per window; low priority (Nice 10, CPUWeight 20) | Negligible |
| Disk | About 4.5 MB a day (≈1.6 GB a year). Decisions are the biggest part | About a year before it needs pruning or compression |
| Kalshi API | Paired: settlement only (~1 batch call/min, never near entries). Passive: about 30 public calls a window | Far below public limits |
| Coinbase API | 9 calls a window | Free, public |
| Cost | **$0 extra**: same VM, no new services, negligible egress | No new paid infrastructure |

## Deployment (staged; each step needs the owner's approval)

| Step | Command | Effect on production |
|---|---|---|
| 0. Review | PR #2; CI runs the tests | None |
| 1. Merge | Merge while the bot is **stopped** (daytime), or run `make hold-bot` first | The deploy restarts only the dashboard. Bot code (publisher hooks, `quote_prices`) loads at the bot's next start |
| 2. Start the worker | `make shadow-start` | None. Passive windows start |
| 3. Paired windows | `make shadow-snapshots-on` | Writes a systemd drop-in. The bot publishes **from its next start** (9 PM timer). No restart now |
| 4. Check | `make shadow-status`, `make shadow-logs`, the dashboard tabs | None |
| 5. Release | `make release-bot` (if held) | Later deploys restart the bot at safe moments again |

**Operations:** `make shadow-status | shadow-logs | shadow-report | shadow-backup | shadow-export | shadow-restore FILE=… | shadow-stop | shadow-start`.

**Rollback without losing data:**
- `make shadow-snapshots-off` takes effect at the bot's next start.
- `make shadow-stop`.
- Reverting PR #2 is also safe, because snapshot publishing is off by default.
- `~/kalshi-shadow` is never deleted by any command.

## Files changed (branch `shadow-trading`, commit `ff92fa7`)

| File | Why |
|---|---|
| `shadow/*.py`, `shadow/experiments.json`, `shadow/models/pricing-frozen-20261214.json`, `shadow/README.md` | The framework (see the sections above) |
| `shadow_publish.py` | Production side: non-blocking snapshot and outcome files |
| `bot.py` (+9 lines) | Calls the publisher after the scan, at the plan and at finish; `buy_combo` returns `quote_prices` |
| `config.py` | `SHADOW_SNAPSHOT_DIR` (empty = off) |
| `telemetry.py` | Dashboard setting `shadow_snapshots` |
| `dashboard.py` | Read-only `/api/shadow/experiments`, `/experiment/<id>`, `/compare`, `/report` |
| `static/index.html`, `static/shadow.js`, `static/style.css`, `static/app.js` | Tabs, experiment and comparison views; mobile layout (wrapping JSON, card table) |
| `deploy/kalshi-shadow.service` | Sandboxed, auto-restarting worker service |
| `deploy/cloud_ctl.py` | Shadow commands; shadow-only deploys never restart the bot; `hold-bot` |
| `Makefile`, `README.md`, `deploy/GOOGLE_CLOUD.md`, `.gitignore` | Commands and docs |
| `tests/test_shadow.py` | 53 tests |
| Docs repo: `backtest/bt/shadow_fixture.py` | Historical fixture replay and cross-checks |

The uncommitted minimum-edge work on the laptop's `kalshi-bot/main` checkout was **not
touched**. The branch was built in a separate worktree (`risk-averse/kalshi-bot-shadow`).

## Known limitations and open methodological issues

**Data and features:**
- **Passive windows aren't production.**
  - The watch reads every 2 s, not 1 s, and the scan lands about 1–2 s after entry.
  - Bot settings that differ from the experiments don't matter, because every experiment
    re-selects from the raw markets.
  - Report passive windows separately; don't pool them with paired ones.
- **Collections** are fetched by the worker (cached for 1 h), not by production at the
  moment of the trade. Changes within the hour are possible but rare.
- **Spot comes from Coinbase,** close to but not identical to Kalshi's settlement index (they
  agreed 99.5% historically). Metals, energy and FX have no distance feature, as in the
  study.

**Pricing and execution:**
- **Observed quotes exist only for the control's combo** (when it equals production's).
  Every other experiment relies on the frozen model, so their profit comparisons are
  model-based. Failure rates and opportunity counts are real observations.
- **Quote size:** production's RFQ size limits reuse of its quotes. Larger virtual stakes
  fall back to the model.
- **Not simulated:** maker depth for single legs, partial fills, and the cash-out monitor.

**Experiment D:** its calibration doesn't separate rule C combos (see above). Expect it to
behave like the control. A recalibrated version would need a new, separately versioned
experiment fitted only on data from before it starts.

**Sample size:** at about 7 bets a day, the 300-trade mark for even rough failure-rate
conclusions takes about 6 weeks. Losses are rare (around 1 in 400 historically), so a
difference in loss rates between experiments needs months.

**Operations:**
- **Storage** grows about 1.6 GB a year. Revisit compression or retention before then.
- **Sandbox dependency:** isolation through systemd needs unprivileged user namespaces
  (standard on Debian 12). If the sandbox doesn't apply, the guard stops the worker. Fixing
  that would mean running it under a separate Linux user, which needs sudo.
- **Not verified on the VM yet:** the e2-micro's actual memory headroom, and the sandbox
  behaviour.
