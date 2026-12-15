# Configuration

## Live settings now (`.env.live`, laptop and VM identical; deployed Dec 13, 4:55 PM ET)

```
KALSHI_ENV=prod
KALSHI_API_KEY_ID=<secret, not shown>
KALSHI_PRIVATE_KEY_PATH=kalshi-key-live.pem
DRY_RUN=false
MIN_PROB=0.98
BET_FRACTION=1.0
LOG_DIR=logs-live
# bet 100% below $45.20 (double the $22.60 start), 50% from $45.20
BET_FRACTION_TIERS=45.20:0.5
# cash out only if a leg reads below 50% on 10 checks in a row (~10 s)
EXIT_BELOW=0.50
EXIT_CONFIRM_CHECKS=10
# never stake more than $100 on one bet (on top of the 100%/50% tiers above)
MAX_STAKE=100
# shaky-leg filter (rule C, loss study Dec 14)
SHAKY_BELOW=0.98
SHAKY_EXEMPT_ABOVE=0.999
```

`MIN_PROB` is **0.99** since Dec 14 (it was 0.98).

**Changed Dec 14, 11:38 PM ET (owner's request, "filter off for tonight").** On the VM and
the laptop:

```
MIN_PROB=0.98            # the $44-night legs (was 0.99)
SHAKY_BELOW=0            # shaky-leg filter OFF (was 0.98)
BET_FRACTION=0.25        # 25% of the balance per bet (was 100% below $45.20)
# BET_FRACTION_TIERS     removed
MAX_STAKE=10             # (was 100)
STOP_BELOW_BALANCE=8     # bot stops itself below $8 (was off)
```

- Exits (50%, 10 checks) and `DRY_RUN=false` are unchanged.
- **Backups:** `~/env.live.before-filteroff-20261214` on the VM; `.env.live.before-sizing-20261214`
  on the laptop.
- **Restart:** the bot was restarted at a safe moment and is running the new code (`d46a8e9`).
- **Expected risk** (11-loss-study.md): a loss on about 37% of nights. At 25% stakes, each loss
  costs about a quarter of the balance.

Backup of the previous file: `kalshi-bot/.env.live.before-maxstake-20261213`.

The other values come from the defaults in `config.py`:

| Setting | Value | Meaning |
|---|---|---|
| Entry | :14/:29/:44/:59 at second 00 | One minute before each 15-minute close |
| `SELECT_PRICE_BASIS` | mid | How a leg's chance is measured when choosing legs |
| `MAX_COMBO_COST` | 0.99 (hard-coded) | **The only price limit**: any quote up to 99¢ is accepted. There is no premium cap any more. |
| `MAX_COMBO_DISCOUNT` | 1.0 (off) | Option to reject suspiciously cheap quotes |
| `QUOTE_WAIT_SECONDS` | 8 | Longest wait for quotes |
| `QUOTE_COMPETE_SECONDS` | 0.3 | After the first acceptable quote, the wait for cheaper ones |
| `ACCEPT_ATTEMPTS` | 3 | Retries on an `expired` accept, trying the next-cheapest quote |
| `EXIT_PRICE_BASIS` | mid | How a leg is priced while monitoring |
| `EXIT_CONFIRM_CHECKS` | 2 (live: 10) | Checks in a row below `EXIT_BELOW` needed to sell |
| `MAX_STAKE` | 0 = no cap (live: 100) | Most dollars staked on one bet, applied after the tiers. New on Dec 13. |
| `MONITOR_INTERVAL` | 1.0s | Time between monitor checks |
| `MONITOR_STOP_BEFORE_CLOSE` | 2s | Stops watching this long before close |
| `EXIT_LIMIT_PRICE` | 0.01 | Cash-out sells at any price |
| `SINGLE_LEG_FALLBACK` | on | Uses a normal order when only 1 leg qualifies |
| `STOP_BELOW_BALANCE` | 0 (off) | Option to halt below a balance |

Tiers use the syntax `THRESHOLD:VALUE[,THRESHOLD:VALUE…]`. The highest threshold reached
wins. A bad value makes the bot refuse to start.

## History of settings changes

| When | Change | Why |
|---|---|---|
| Dec 10 | Live start: $10, `BET_FRACTION=1.0`, `MIN_PROB=0.98`, `EXIT_BELOW=0.90`, premium cap 3¢ | Original algorithm |
| Dec 11 | `QUOTE_COMPETE_SECONDS` 1.5 → 0.3, `ACCEPT_ATTEMPTS=3` | 5 of 9 accepts expired |
| Dec 11 | `BET_FRACTION_TIERS=45.20:0.5` | Protect gains once the balance doubles (start $22.60 after a $10 top-up) |
| Dec 11 | `MAX_COMBO_PREMIUM=0.09`, tiers `45.20:0.05` | More fills while small |
| Dec 12 | `EXIT_BELOW` 0.90 → **0.80** | The XRP false-alarm cash-out |
| Dec 12 | Removed the 9¢/5¢ premium lines (back to 3¢) | The 9¢ cap never changed a fill; the backtest says a higher premium loses money |
| Dec 12, 9:40 PM ET | **Premium cap removed from the code**; `MAX_COMBO_COST=0.99` only | Owner's decision, made outside the chat |
| Dec 14, from the 9 PM run | `MIN_PROB` 0.98 → **0.99**; shaky-leg filter on: `SHAKY_BELOW=0.98`, `SHAKY_EXEMPT_ABOVE=0.999` (60s lookback) | Loss study rule C: 1 loss per ~372 bets instead of 44 (11-loss-study.md) |
| Dec 13, deployed 4:55 PM ET (first night: Dec 13→14) | `EXIT_BELOW` 0.80 → **0.50**, `EXIT_CONFIRM_CHECKS` 2 → **10**, new **`MAX_STAKE=100`** (tiers unchanged) | Matches the $100 → ~$8,000 backtest run (10-cashout-backtest.md). Without a cap, the bot stalls once half the balance is more than makers will fill. |

## Notes on the premium cap

- **Backtest (premium paid over fair, held to settlement):** 3¢ +1.85% per bet, 5¢
  +0.45%, 6¢ −0.21%, 9¢ −2.17%.
- **Dec 11→12:** all 16 fills were at most 2.6¢ over fair.
- **Dec 12→13, no cap:** 19 fills. 17 were at most 2.64¢ over fair; 2 were 3.52¢ and
  3.72¢ over. Both of those won.
- **Skipped windows** (`no_acceptable_quote`) are caused by the **99¢ ceiling**, not a
  premium cap. A combo worth 98.5¢ quoted at 99.5¢ can't be bought.
- **If you want a cap back:** restore `MAX_COMBO_PREMIUM` in code (see git history,
  commit `0210448`), then set e.g. `MAX_COMBO_PREMIUM=0.04` or `0.05`.
