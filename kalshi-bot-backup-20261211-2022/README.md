# Kalshi 15-Minute Combo Bot

At minute :14 of every 15-minute window, this bot:

1. Scans every 15-minute crypto, commodity and FX market closing in that window.
2. Keeps each market where YES or NO costs at least `MIN_PROB` (default 98¢ = 98%).
3. Bundles every qualifying leg into one Kalshi Combo.
4. Bets `BET_FRACTION` of your available balance on it (default 1.0 = everything).
5. Checks every leg once a second until the window closes. If any leg's price on your side drops below `EXIT_BELOW` (default 90%), it sells the whole position at whatever price it can get.

### How the cash-out works
- **Combo:** it places an immediate sell order on the combo at any price. If that doesn't fully fill (combos may have no public order book), it sells the rest through an RFQ to the best maker bid. If no maker quotes or Kalshi refuses the RFQ, it tries again every few seconds until the window closes. The bot closes its buy RFQ right after each combo fills, because Kalshi allows only one open RFQ per market and an open buy RFQ blocks the cash-out RFQ.
- **Single leg:** it places an immediate sell order at any price.
- By default it watches the **midpoint** of each leg's bid/ask on your side. Set `EXIT_PRICE_BASIS=bid` to watch the bid instead. That's stricter: on thin books it will cash out more often.
- A leg has to read below 90% on **2 checks in a row** (`EXIT_CONFIRM_CHECKS`) before the bot sells. A single bad reading, like the order book emptying for a moment, is ignored. A check with no price data neither counts toward a sale nor resets the count.
- It stops checking 2 seconds before close, then holds to settlement.

It also logs every market's prices at :14 to `logs/snapshots.csv`. Once you join that file with the settlement outcomes, you can check whether 98¢ legs actually win more than 98% of the time.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env      # then fill in your key ID
```

1. Create a **demo** account at demo.kalshi.co and make an API key in its settings. Save the private key file next to `bot.py` as `kalshi-key.pem`.
2. Put the key ID in `.env` as `KALSHI_API_KEY_ID`.
3. Run one test cycle: `python bot.py --once`
4. Run continuously: `python bot.py` (leave it running; a cheap always-on machine or VPS works best).

Keep your computer's clock synced (it is by default on Mac/Windows), because the bot fires on your local clock.

## Going live (in this order)

| Step | `.env` change | What happens |
|---|---|---|
| 1 | (defaults) | Demo account, dry run: logs the legs and plan only |
| 2 | `DRY_RUN=false` | Demo account, real (fake-money) combos and orders |
| 3 | `KALSHI_ENV=prod` + prod API key | Real money |

## Check these on demo before step 3

Kalshi's docs leave three details unclear, so each one is a setting:

- **Which side you hold after accepting a quote.** After the first demo combo fills, open Portfolio and confirm you hold **YES** on the combo. If you hold NO, set `ACCEPT_SIDE_TO_BUY_YES=no`.
- **Whether the 15-minute markets show up in a combo collection.** The log line `dropped ...: not in collection` means they don't. If every leg gets dropped, the bot falls back to a single-leg order (or skips, if `SINGLE_LEG_FALLBACK=false`).
- **Buying NO on a single leg.** The bot sells YES at (1 − NO price), which Kalshi's v2 orders treat as buying NO. Confirm the position shows as NO.

## Settings (`config.py`, overridable in `.env`)

| Setting | Default | Meaning |
|---|---|---|
| `MIN_PROB` | 0.98 | Minimum price for a leg to qualify |
| `BET_FRACTION` | 1.0 | Share of balance bet each cycle |
| `ENTRY_MINUTE` / `ENTRY_SECOND` | 14 / 0 | When to fire inside each window |
| `MAX_COMBO_PREMIUM` | 0.03 | Reject quotes costing more than (product of leg prices) + 3¢ |
| `QUOTE_WAIT_SECONDS` | 8 | How long to wait for combo quotes |
| `SINGLE_LEG_FALLBACK` | true | Bet a single leg when there are too few legs for a combo |
| `EXIT_BELOW` | 0.90 | Cash out if any leg falls below this |
| `EXIT_PRICE_BASIS` | mid | `mid` or `bid` price used for the exit check |
| `MONITOR_INTERVAL` | 1.0 | Seconds between leg checks |
| `EXIT_LIMIT_PRICE` | 0.01 | Lowest price accepted when cashing out (0.01 = any price) |
| `STOP_BELOW_BALANCE` | 0 | Stop the bot if balance drops below this (0 = off) |
| `SERIES` | 21 series | Which 15-minute markets to scan |

## Dashboard

A web page that shows what the bot is doing, so you don't have to watch the terminal.

```bash
pip install -r requirements.txt   # once, to install flask
python dashboard.py               # opens http://localhost:8601
```

Run it in a second terminal next to the bot, or start both with `make run`
(`make run ENV_FILE=.env.live` for the live bot). It shows:

- whether the bot is running, DEMO or LIVE, DRY RUN or TRADING, and a countdown to the next entry
- this window's legs, and while monitoring, each leg's live price against the exit line and its low-reading count
- balance over time, every window's outcome (held, cashed out, no fill, ...) and an activity feed
- a tab for each `logs*` folder, so the demo and live bots can be watched side by side

It is read-only: it never talks to Kalshi or loads your key. It only reads
`status.json`, `events.jsonl` and `cycles.csv`, which the bot writes to its log folder.
Closing the dashboard never affects the bot.

To require a password, copy `.env.dashboard.example` to `.env.dashboard` and set
`DASHBOARD_PASSWORD` (the browser asks for it; any username works).

## Running on Google Cloud

To keep the bot running when your laptop is closed, see `deploy/GOOGLE_CLOUD.md`:
a free-tier VM, services that start the bot and dashboard at boot and restart them
after a crash, and two ways to reach the dashboard.

## Logs

- `logs/cycles.csv`: one row per window with the legs, stake, plan and result
- `logs/snapshots.csv`: every scanned market's bid/ask at entry time (your backtest data)
- `logs/status.json`: what the bot is doing right now (for the dashboard)
- `logs/events.jsonl`: one line per scan, plan, buy, exit trigger, error and stop (for the dashboard)
