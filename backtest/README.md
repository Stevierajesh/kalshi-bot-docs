# Kalshi bot backtest

Replays the 15-minute combo bot (`../kalshi-bot`) over real Kalshi history and
reports, separately:

1. **Predictive accuracy** (historical): do legs priced at 98%+ actually win
   that often? Do the bot's combos win as often as their independence-based
   fair price implies?
2. **Financial viability** (model): expected return per $1 bet across combo
   premiums (−1¢ to +3¢), quote availability, cash-out outcomes (full / partial
   / failed), trigger detection and single-leg fill assumptions.
3. **Bankroll survival** (model): four sizing strategies (all-in, 50%,
   fixed-dollar cap, fixed cap with protected profits) from $10, $100 and
   $1,000, with payout delays of 0/15/30/60 minutes, plus resampled ruin odds.
4. **Parameter sweep**: MIN_PROB × EXIT_BELOW × max legs, ranked on the first
   60% of history, checked on the next 20%, and run once on the final 20%.
5. **Validation** against the live cloud bot's own logs.

It only reads public market data (no API key, no trading) and never modifies
`../kalshi-bot` or the cloud server. The bot's decision functions are imported
from `../kalshi-bot/bot.py` so leg selection is identical.

## Use

```bash
make setup            # once
make fetch DAYS=7     # quick validation download (~2 min)
make fetch DAYS=180   # full history (~40 min, resumes if interrupted)
make test             # unit tests
make backtest         # -> out/report.html (+ CSVs in out/)
make live-logs live-check   # compare with the live bot (reads the cloud logs)
```

`make coverage` shows what's downloaded and any gaps (e.g. Thursday 3–5 AM ET pauses).

## Files

| Path | What |
|---|---|
| `bt/fetch.py` | downloader (markets from `/markets` and `/historical/markets`, 1-minute candles in one batch request per window) |
| `bt/snapshot.py` | rebuilds the :14 entry quotes from candles ending at or before :14:00 (no look-ahead) |
| `bt/botlink.py` | imports the live bot's functions without loading its `.env` or writing into it |
| `bt/strategy.py` | builds the bot's plan per window (COMBO / SINGLE / SKIP) |
| `bt/execution.py` | outcome of one bet under a `Scenario` (all modelled assumptions live here) |
| `bt/portfolio.py` | chronological simulation and the four sizing strategies |
| `bt/analysis.py` | the three evaluations, bootstrap and chronological sweep |
| `bt/report.py`, `bt/run.py` | HTML report and the command-line entry point |
| `bt/live_check.py` | backtest vs live bot comparison |
| `data/kalshi.db` | downloaded data (SQLite) |
| `out/` | `report.html`, `results.json`, CSVs (calibration, viability, survival, ruin odds, sweep, trades) |

## What is and isn't modelled

Historical (real): entry quotes, leg and combo results, market gaps.
Modelled (no public history): combo quote prices and availability, the
second-by-second cash-out monitor (judged from 1-minute candles), cash-out sale
prices, single-leg fill sizes, payout delays. Every modelled value is a
`Scenario` setting in `bt/execution.py`, and the report shows a range for each.
See the report's "Assumptions and limitations" section for the full list.
