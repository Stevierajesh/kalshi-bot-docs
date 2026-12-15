# Overview

## The strategy

Kalshi lists 15-minute crypto markets, such as "Will BTC be above $X at 9:15?". With
about a minute left, many of them are priced at 98–99.9%: the price is far enough from the
strike that the outcome is nearly certain.

Every 15 minutes the bot does the following:

1. **At :14, :29, :44 and :59, second 00** (one minute before each window closes), it
   scans 21 series. These are 15-minute crypto (BTC, ETH, SOL, XRP, DOGE, BNB, HYPE, NEAR,
   ZEC, …), metals, oil, gas and FX. Many of them have no open market at a given time.
2. It keeps every leg whose likelier side is at least **98%** (`MIN_PROB`). The price
   used is the mid between bid and ask, or the bid if nobody is selling.
3. If 2 or more legs qualify, it builds a **combo** (a parlay: all legs must win) in the
   collection `KXMVESPORTSMULTIGAMEEXTENDED-R`, and buys combo YES by **RFQ**: it asks
   market makers for quotes and accepts the cheapest acceptable one. If only one leg
   qualifies, it places a normal order on that leg.
4. It stakes the whole balance, or 50% once the balance is $45.20 or more, and never more
   than `MAX_STAKE` ($100) on one bet.
5. It **watches every leg each second** until 2 seconds before close. If any leg reads
   below `EXIT_BELOW` on `EXIT_CONFIRM_CHECKS` checks in a row, it sells the whole combo
   at any price (emergency cash-out). The settings are 50% and 10 checks (they were
   80% and 2 until Dec 13).
6. Otherwise the combo settles at $1 per contract when every leg wins.

**Fair price** = the product of the legs' prices. A 7-leg combo of 99% legs is worth
about 93¢. Makers usually quote above fair; the difference is the "premium".

**Fee**: 0.07 × P × (1 − P) per contract, which is small at prices near $1.

## Why it can lose

- **A leg really fails.** Then the whole stake is lost, unless the cash-out saves part of it.
  This first happened live on Dec 14: NEAR finished exactly on its strike, and the balance
  went from $44.22 to $1.94.
- **Shaky legs.** Legs whose price dipped below 98% in the minute before entry cause 85%
  of leg losses, though they're only 40% of legs (11-loss-study.md). The bot currently
  can't see this: it only looks at the price at the moment it scans.
- **Weekday nights.** From Sunday evening to Friday, metal, energy and currency markets
  are open too. Combos then have 10–20 legs, and those markets fail about twice as often
  as crypto.
- **False alarms.** In the last minute, a price sitting near the strike swings wildly.
  The cash-out can sell a combo that would have won. This happened 3 times in the first
  4 nights (see 07-live-results.md).
- **All-in sizing.** One full loss wipes out the account. The backtest shows that
  all-in sizing eventually ends unable to bet, even though each bet wins about 97.5% of
  the time.

- **Paying the spread.** Makers price a combo at about the product of the legs' **ask**
  prices, not at the mid-price fair the bot computes. On weekday combos with 11+ legs, that
  difference is about 6¢. At those prices, the old strategy had no edge (12-five-studies.md).

## Code layout: `kalshi-bot/`

| File | Role |
|---|---|
| `bot.py` | Main loop: scan, plan, `buy_combo`, `monitor`, `cash_out`, `rfq_sell` |
| `config.py` | All settings, read from the env file named by `ENV_FILE` |
| `kalshi_client.py` | Signed REST client (RSA key) |
| `telemetry.py` | Writes `status.json`, `events.jsonl`, `cycles.csv`, `snapshots.csv` to `LOG_DIR` |
| `dashboard.py` + `static/` | Password-protected web dashboard (Flask) on port 8601 |
| `tests/` | `fake_kalshi.py` (simulated exchange) + `test_execution.py` (buy/sell-path tests) |
| `deploy/` | systemd units, `cloud_ctl.py` (safe start/stop/schedule), `GOOGLE_CLOUD.md` |
| `Makefile` | Local run targets and cloud control targets |

Env files (not in git): `.env` (demo), `.env.live` (production), `.env.dashboard`
(dashboard password, host and port). Keys: `kalshi-key.pem` (demo) and
`kalshi-key-live.pem` (live).

Run the tests with `venv/bin/python -B -m unittest discover -s tests`.
