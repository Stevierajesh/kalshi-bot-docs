# Backtest

**Folder:** `risk-averse/backtest/`. See its README for commands.

## How it works

- **Data:** Kalshi markets and 1-minute candles are fetched into SQLite (WAL mode).
  - Fetching uses adaptive pacing on HTTP 429.
  - Data before the archive cutoff (Oct 11) comes from `/historical/markets` and the
    per-market `/historical/markets/{ticker}/candlesticks` endpoint. The batch candle
    endpoint returns nothing for Jun–Sep.
- **Bot logic:** `bt/botlink.py` imports the bot's own functions (leg selection, tiers,
  stake) without loading `.env` and without writing bytecode. The backtest therefore
  uses the same rules as the live bot.
- **No look-ahead:**
  - decisions use only the candle data available at the entry minute;
  - the data is split chronologically 60/20/20 (train/validate/test).
- **Execution models:**
  - premium over fair;
  - chance a quote is available;
  - exit mode (full, partial or failed cash-out);
  - trigger basis (estimate or close);
  - single-leg fills;
  - delay.
- **Sizing strategies:** `original` (all-in), `percent`, `cap`, `cap_protect`, `tiered`.
- **Survival:** day-block bootstrap. Ruin = the stake is below $1 and nothing is locked.

## Commands

```bash
make fetch DAYS=180          # resume the archive download (it is resumable)
python -m bt.run --days 69 --bootstrap 2000 --out out/report.html
python -m bt.run --days 69 --hours 22-8 --tz America/New_York --out out/night-22-08/report.html
```

## Reports

- `out/report.html`: 69 days, 5 strategies
- `out/night-22-08/report.html`: 10 PM–8 AM ET only
- `out/report-7day.html`: last 7 days

## Findings (Oct 4–Dec 11, 6,459 windows)

- **Legs at 98% or more won 99.77%** of the time, against 99.43% implied by price.
- **Combos won 97.55%** against 93.76% implied. Legs fail together *less* than
  independence predicts: 2 or more legs failed together 10 times, against 14.7 expected.
  *Corrected Dec 14 (13-robustness.md):* that comparison used the legs' prices as their
  failure chances. With real failure rates, legs fail together about 5× **more** than
  independence predicts (13 vs 2.4).
- **Expected value per bet at a +1.35¢ premium:** −1.08% with modelled cash-outs, but
  **+3.01% held to settlement**.
- **About 88% of cash-out triggers were on combos that would have won.** The cash-out
  rule costs more than it saves.
- **Premium sweep (held to settlement):** 3¢ +1.85%, 5¢ +0.45%, 6¢ −0.21%, 9¢ −2.17%.
- **Survival:** every sizing strategy eventually ended unable to bet in the bootstrap.
  All-in sizing and the tiered rule from $10 behave almost the same.

## Cash-out rule study (Dec 13)

`bt/exit_study.py` replays the cash-out monitor second by second from Kalshi's public trade
prints, which the 1-minute candles can't do. Results are in 10-cashout-backtest.md.

**Harness changes made on Dec 13:**
- `bt/botlink.py` and `bt/execution.py` now run against the current bot. The bot has no
  `MAX_COMBO_PREMIUM`, so `MAX_COMBO_COST` (0.99) is the only price limit.
- The database was extended to Dec 13, 20:30 UTC.

## Loss study (Dec 14)

`bt/loss_study.py` measures each chosen leg's prices over the 5 minutes before entry and
compares legs that lost with legs that won, over 108 days and 96,699 legs.
- **Shaky legs** (dipped below 98% in the minute before entry) are 40% of legs but **85%
  of losses**.
- Dropping them cuts combo losses from 1 in 44 bets to about 1 in 227, at the same EV per
  bet.

Full results are in 11-loss-study.md.

## Five studies (Dec 14)

`bt/studies.py` runs five studies over the same 108 days. Results are in 12-five-studies.md.
- **New data:** `bt/fetch_spot.py` downloads 1-minute Coinbase candles for the 9 crypto
  assets into `data/spot.db`. `bt/live_econ.py` turns the VM journal into one record per
  window, with every quote, the fill and the leg results.
- **New price model:** a combo costs the product of the legs' historical asks plus a residual
  drawn from live quotes, with a 94.3% fill rate. **The old "fair (mid) + 1.35¢" assumption
  is too optimistic.** Live makers charged +3.05¢ over mid (median) but only +0.19¢ over the
  ask product.
- **Main result:** at real prices, the unfiltered strategy loses about 0.2% per bet. The live
  rule C makes about +1.4% per bet on about 7 bets a day.

## Robustness (Dec 14)

Results are in 13-robustness.md.
- `bt/audit.py`: look-ahead audit. Candles are end-labelled, and the entry data holds nothing
  from after entry.
- `bt/robustness.py`: bootstrap over days, live quotes and fill rate, plus bankroll survival
  paths under adverse scenarios.
- `bt/prospective.py`: frozen pricing model (`prospective/model-frozen-20261214.json`) and
  out-of-sample checks on new journal data.

## Status

The 180-day archive download stopped part-way, with about 77 days complete. It can be
resumed with `make fetch DAYS=180` or `python -m bt.fetch --archive-only`.
