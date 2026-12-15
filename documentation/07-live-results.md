# Live results (real money, cloud VM)

All times are ET unless marked UTC. The raw logs are in `risk-averse/cloud-logs/`.

## Summary of every cloud run

| Run (ET) | Results | Balance | Notes |
|---|---|---|---|
| Dec 10, 11:41–11:48 AM | none | $10.00 | Setup and restart |
| Dec 10, 11:48 AM–1:44 PM | 1 executed, 7 no quote | $10.00 → $10.34 | |
| Dec 10, 9:03 PM → Dec 11, 10:26 AM | 3 executed, 45 no quote, **5 errors** | $10.34 → $12.80 | The errors were `expired` accepts, which led to the quote-expiry fix |
| *(+$10 deposited)* | | $22.60 | New baseline |
| Dec 11, 8:46 PM → Dec 12, 9:42 AM | 16 executed, 34 no quote, 1 cancelled | $22.60 → $29.83 → **$22.97** | XRP false-alarm cash-out |
| Dec 12, 9:47 PM → Dec 13, 8:00 AM | 19 executed, 21 no quote, 1 cancelled | $22.97 → **$23.12** (then $23.44 after the last settlement) | First scheduled run; NEAR false-alarm cash-out |
| Dec 13, 9:00 PM → Dec 14, 8:00 AM | 31 executed, 11 no quote, 2 cancelled | $23.44 → $44.22 → **$1.94** | Weekday night (7–20 legs); ZEC false alarm; **NEAR real loss** |
| *(+$10 deposited Dec 14, 1:47 PM; $9.80 after the 20¢ fee)* | | | |
| Dec 14, 1:02 PM → (running) | to 2:29 AM: **3 executed, 31 no quote** | $1.94 → **$12.06** (+$0.32 from bets) | Started early by hand; first run with the shaky-leg filter and `MIN_PROB=0.99`; quotes mostly 99.3¢–100¢ |

**Record after 4 nights:**
- Every combo held to settlement from Dec 11 to Dec 14 has won: 62 out of 62 (15 + 18 + 29),
  plus 3 of 3 on the Dec 14 afternoon run.
- 4 cash-outs: 3 were false alarms (XRP, NEAR, ZEC) and 1 was a real loss (NEAR, Dec 14).
- The real loss took about 96% of the balance, because the bot stakes everything.

**Log files** (`risk-averse/cloud-logs/`, one per pull, each covering everything since
Dec 10):

| File | Covers |
|---|---|
| `kalshi-bot-20261210-1322.txt` | first live runs |
| `kalshi-bot-20261211-1846.txt` | to Dec 11 evening |
| `kalshi-bot-20261212-0943.txt` | to Dec 12 morning |
| `kalshi-bot-20261213-1534.txt` | to Dec 13 afternoon (adds the schedule timers) |
| `kalshi-bot-20261214-1105.txt` | to Dec 14 morning (adds the dashboard) |

**Money in vs. now (Dec 14, 8:30 PM):** $30 deposited ($29.60 after fees), balance
$12.06, no open bets: trading result **−$17.54**.

## Night of Dec 11→12: XRP false alarm

- **9:29:00:** bought a 6-leg combo (BTC yes, XRP no, BNB yes, HYPE yes, NEAR yes, ZEC no):
  30.21 contracts at 98.6¢ = $29.83, against a fair value of 97.1%.
- **9:29:02–07:** while the maker confirmed, XRP NO slid from 99.4% to about 92%. The
  fill landed after the leg had already dropped.
- **9:29:15–16:** XRP NO read **80.5%** twice. Under the 90% rule, the bot sold.
  - The first maker cancelled.
  - The second bought 29.21 at **76.9¢** and 1 at 82.9¢ (Kalshi fills), so about $22.92
    came back after fees.
- **The drop was real, not a glitch.** Kalshi trades show thousands of contracts at
  58–88% (low of 58% at 9:29:18), and a recovery to 96% by 9:29:30.


XRP NO trades, from Kalshi's public trade history:

| Time (ET) | XRP NO trading at | What happened |
|---|---|---|
| 9:29:00 | 99.4% | The bot scans and picks the leg |
| 9:29:02–05 | 98% → 97% | Slipping while the bot buys |
| 9:29:06 | 90–94% | 3,200 contracts trade |
| 9:29:07 | ~92% | The bot's buy fills, below the 99.3% it was priced at |
| 9:29:12–14 | 80–92% | |
| 9:29:15–16 | 68–86% | The bot reads 80.5% twice and sells |
| 9:29:18 | low of 58% | 4,500 contracts trade |
| 9:29:30 | 96% | Recovering |
| 9:29:43 | 99.8% | |

- **Buy timing:** the bot priced the combo from the 9:29:00 scan, but the fill came at
  9:29:07. Scan 0.8s + combo/RFQ 0.9s + quote competition 0.4s + maker confirmation 5.2s.
  The leg had dropped during the confirmation, which nothing can undo once a quote is
  accepted.
- **Result:** XRP finished at **$0.7855 against a $0.7857 strike**. NO won by $0.0002.
  **All 6 legs won.** Holding would have paid $30.21, so the cash-out cost about $7.30.
- **Follow-up:** `EXIT_BELOW` was lowered 90% → 80%. A pre-accept re-check was
  considered and rejected: it wouldn't have helped, because XRP was still 98.5% at
  accept time.

## Night of Dec 12→13: first scheduled run, NEAR false alarm

**Settings:** exit below 80%, no premium cap (99¢ ceiling only), 100% stake below
$45.20, 50% from $45.20.

**Schedule:** enabled at 9:47 PM, so the bot started right away. The 8:00 AM stop found a
safe moment and stopped at exactly 8:00:00.

**Activity:**
- 41 windows with a plan: 19 executed, 21 `no_acceptable_quote` (every quote above
  99¢), 1 `cancelled` (12:59 AM; the maker didn't confirm, nothing held).
- One accept **expired** at 2:59 AM. The retry logic accepted the next quote, and the bet
  executed. The fix works.
- 18 combos were held to settlement and **all won**.

**Fill premiums over fair:**
- median about 1.1¢;
- range −0.45¢ to 3.72¢;
- two fills were above 3¢ (3.52¢ and 3.72¢), now possible because there's no cap. Both won.

**NEAR cash-out, 3:59 AM:**
- **3:59:00:** bought a 7-leg combo (BTC no, ETH no, XRP no, DOGE no, BNB no, NEAR yes,
  ZEC yes): 27.4 contracts at 97.8¢ = $26.86.
- **3:59:03–17:** NEAR YES fell from 98.6% to about **6%** (lowest 5.7% at 3:59:17). It
  was a violent swing around the strike.
- **3:59:23–24:** the bot read 26.5% twice and sold. Even the 80% rule fires on a move
  this big.
- **Sale price:** the log says "accepted at 0.5210", but **Kalshi's fill was 74.9¢**
  (27.4 contracts, $0.36 fee), so $20.16 came back. See the reporting issue in
  05-execution-and-bugs.md.
- **Result:** NEAR finished at **2.5152 against a 2.515 strike**. YES won by $0.0002.
  **All 7 legs won.** Holding would have paid $27.40, so the cash-out cost about $7.24.
- **The night:** about +$3.89 before the cash-out, −$6.70 on the cash-out, and +$2.94
  after it.

## Pattern so far

- **Settlement record:** 2 nights, 2 cash-outs, both false alarms. In each case the leg
  finished within **$0.0002** of the strike. Every combo held to settlement has won
  (33 out of 33 across those two nights).
- **Why the last minute is risky:** when the underlying price sits near the strike in
  the final 30–45 seconds, the market swings between about 5% and 99% within seconds. A
  price-threshold exit can't tell a dip that recovers from a real loss.
- **Backtest agreement:** about 88% of triggers would have won, and holding to settlement
  had the better expected value.
- **The choice that remains:** keep the cash-out (it protects against a real failure,
  which hasn't happened live yet), make it stricter (lower `EXIT_BELOW` or more
  `EXIT_CONFIRM_CHECKS`), or turn it off (`EXIT_BELOW=0`). This is the owner's call.
  Backtest it first.

## Night of Dec 13→14 (Sunday night): first real loss

**Settings:** exit below 50% on 10 checks in a row, `MAX_STAKE=100`, no premium cap,
100% stake below $45.20.
**Log:** `cloud-logs/kalshi-bot-20261214-1105.txt`.

**Result:** $23.44 → peak $44.22 → **$1.94**.
- 44 windows with a plan: 31 executed, 11 no acceptable quote, 2 cancelled.
- 29 combos held to settlement and all won (Kalshi shows 29 paid settlements). 2 cash-outs and 1 held scare (below).
- The schedule started the bot at 9:00 PM and stopped it at 8:00:01 AM, cleanly.

**What was different: a weekday night.** On Sunday evening the commodity and FX
15-minute markets reopen, so the bot scanned 21 markets instead of 9.
- Combos had **7–20 legs** (fair 0.88–0.97), against 6–9 on the weekend nights.
- **With no premium cap, it paid a median of about 5¢ over fair, up to 8.6¢.** The
  backtest says more than about 6¢ has negative EV.

**Events (ET):**
- **10:59 PM, ZEC cash-out (false alarm).**
  - ZEC YES read 37% for 10 seconds and the bot sold 27.42 contracts.
  - The fill was **96.8¢** (bought at 98.8¢), so it cost only about $0.95 compared with
    holding.
  - ZEC won: final 711.5994 against a 711.5864 strike.
- **4:14 AM, NATGAS scare, held.**
  - NATGAS NO read 33% on 7 checks, then the window ended before the 10th.
  - NATGAS finished at 3.37297 against a 3.3734 strike, so NO won.
  - **The 10-check rule saved this one.** The old 80%/2 rule would have sold it.
- **Unexplained +$4.24 between 4:45 and 4:59 AM.**
  - After the 4:44 bet settled (38.21 contracts), the balance should have been about
    $38.31, but the bot read $42.55.
  - No settlement, fill or deposit accounts for it; the only deposits are the two $10 ones.
  - Check the activity history in the Kalshi app (maybe a reward or rebate).
- **5:59 AM, NEAR: real loss.**
  - The 12-leg combo cost 98.0¢ against a fair value of 93.2%, 45.05 contracts, a $44.22
    stake. That was **$0.98 below the $45.20 threshold** where stakes drop to 50%.
  - NEAR NO read 16.5% for 10 checks. The bot sold at **4.2¢** and recovered about $1.76.
  - NEAR finished at **2.5054, exactly on the 2.5054 strike**. That resolves YES, so the
    NO side lost and the combo lost.
  - Holding would have paid $0. The cash-out saved about $1.76.
- **After that:** 5 more wins on about $1.80 stakes, ending at $1.94.

**Every bet that night:**

| Time (ET) | Legs | Fair | Paid | Premium | Stake | Outcome |
|---|---|---|---|---|---|---|
| 9:14 PM | 11 | 94.5% | 97.4¢ | +2.9¢ | $23.44 | won (held) |
| 9:29 PM | 14 | 93.7% | 97.6¢ | +3.9¢ | $24.02 | won (held) |
| 9:44 PM | 14 | 93.3% | 96.3¢ | +3.0¢ | $24.57 | won (held) |
| 9:59 PM | 16 |  |  |  |  | cancelled |
| 10:14 PM | 10 | 95.4% | 98.3¢ | +2.9¢ | $25.45 | won (held) |
| 10:29 PM | 18 | 92.0% | 98.0¢ | +6.0¢ | $25.86 | won (held) |
| 10:44 PM | 13 | 91.3% | 96.9¢ | +5.6¢ | $26.35 | won (held) |
| 10:59 PM | 14 | 93.3% | 98.8¢ | +5.5¢ | $27.13 | cashed out (ZEC, false alarm): sold 96.8¢ |
| 11:14 PM | 7 | 96.8% | 96.5¢ | -0.3¢ | $26.50 | won (held) |
| 11:29 PM | 13 | 90.2% | 96.8¢ | +6.6¢ | $27.40 | won (held) |
| 11:44 PM | 9 |  |  |  |  | no acceptable quote |
| 11:59 PM | 12 | 93.7% | 96.8¢ | +3.1¢ | $28.24 | won (held) |
| 12:14 AM | 15 | 91.9% | 98.3¢ | +6.4¢ | $29.11 | won (held) |
| 12:29 AM | 10 | 93.6% | 97.0¢ | +3.4¢ | $29.57 | won (held) |
| 12:44 AM | 14 | 91.9% | 97.6¢ | +5.7¢ | $30.43 | won (held) |
| 12:59 AM | 11 |  |  |  |  | no acceptable quote |
| 1:14 AM | 14 |  |  |  |  | no acceptable quote |
| 1:29 AM | 10 |  |  |  |  | no acceptable quote |
| 1:44 AM | 14 | 91.1% | 98.4¢ | +7.3¢ | $31.12 | won (held) |
| 1:59 AM | 9 | 96.0% | 98.6¢ | +2.6¢ | $31.59 | won (held) |
| 2:14 AM | 15 | 93.5% | 98.7¢ | +5.2¢ | $32.01 | won (held) |
| 2:29 AM | 19 |  |  |  |  | no acceptable quote |
| 2:44 AM | 10 |  |  |  |  | no acceptable quote |
| 2:59 AM | 11 | 91.2% | 98.8¢ | +7.6¢ | $32.40 | won (held) |
| 3:14 AM | 8 | 93.5% | 97.5¢ | +4.0¢ | $32.77 | won (held) |
| 3:29 AM | 20 | 88.2% | 96.0¢ | +7.8¢ | $33.55 | won (held) |
| 3:44 AM | 13 |  |  |  |  | no acceptable quote |
| 3:59 AM | 9 | 95.0% | 97.9¢ | +2.9¢ | $34.85 | won (held) |
| 4:14 AM | 14 | 90.3% | 97.5¢ | +7.2¢ | $35.54 | won (held; NATGAS scare 7/10) |
| 4:29 AM | 10 | 96.1% | 98.5¢ | +2.4¢ | $36.39 | won (held) |
| 4:44 AM | 14 | 92.0% | 96.3¢ | +4.3¢ | $36.90 | won (held) |
| 4:59 AM | 12 |  |  |  |  | no acceptable quote |
| 5:14 AM | 11 | 93.6% | 97.0¢ | +3.4¢ | $42.55 | won (held) |
| 5:29 AM | 13 | 93.7% | 98.9¢ | +5.2¢ | $43.77 | won (held) |
| 5:44 AM | 18 |  |  |  |  | cancelled |
| 5:59 AM | 12 | 93.2% | 98.0¢ | +4.8¢ | $44.22 | **lost**: cashed out (NEAR, real loss) at 4.2¢ |
| 6:14 AM | 12 |  |  |  |  | no acceptable quote |
| 6:29 AM | 14 |  |  |  |  | no acceptable quote |
| 6:44 AM | 20 | 89.1% | 97.7¢ | +8.6¢ | $1.78 | won (held) |
| 6:59 AM | 14 | 90.7% | 98.5¢ | +7.8¢ | $1.82 | won (held) |
| 7:14 AM | 13 | 94.4% | 98.6¢ | +4.2¢ | $1.84 | won (held) |
| 7:29 AM | 16 |  |  |  |  | no acceptable quote |
| 7:44 AM | 15 | 91.8% | 98.3¢ | +6.5¢ | $1.87 | won (held) |
| 7:59 AM | 13 | 91.4% | 97.6¢ | +6.2¢ | $1.90 | won (held) |

**The NEAR leg was shaky before the bot bought it.** The bot doesn't make its own
prediction: it bets on legs the market already prices at 98% or more, and at 5:59:00 the
market priced NEAR NO at 99.35%. The combo's fair value was 93.2%, so a loss like this
is expected about once in 15 bets of that kind. But NEAR NO's trades in 10-second
buckets show it had been a coin flip a minute earlier:

| Time (ET) | NEAR NO trading at |
|---|---|
| 5:58:00 | **54–75%** |
| 5:58:10 | 69–94% |
| 5:58:20 | 89–96% |
| 5:58:50 | 99%, when the bot scanned and picked it |
| 5:59:00 | 49–99.9% (bot's buy fills at 5:59:05) |
| 5:59:10 | 33–61% |
| 5:59:20 | 13–39% |
| 5:59:30 onwards | 0.1–65% |

The bot only sees the price at the moment it scans. This led to the loss study
(11-loss-study.md): legs that dipped like this in the minute before entry cause 85% of
all leg losses.

**Lessons:**
- **The loss the backtest predicted happened**: about one real loss every 37 bets, and
  all-in sizing loses everything at once.
- **Shaky legs are the main cause of losses** (11-loss-study.md). A rule that drops legs
  that dipped below 98% in the minute before entry would have dropped this NEAR leg.
- **Weekday nights mean many more legs.** Combined with no premium cap, that gave lower
  fair values and higher premiums than any previous night.

## Dec 14 afternoon (filter on): few fills

- Started by hand at 1:02 PM ET, so it trades before the 9 PM schedule; the 9 PM timer
  leaves a running bot alone.
- Startup log: `shaky-leg filter: drop legs below 98.0% within 60s before entry (legs at
  99.9%+ exempt)`; every window logs `watched 21 markets for 59s before entry (58 reads)`.
- To 2:29 AM: 34 windows, 3 bets (1:44 PM $1.94, 2:59 PM $11.76, 4:14 PM $11.93), all won,
  +$0.32.
- The other 31 windows: quotes of 99.3¢–100¢, above the 99¢ limit. The filter drops 1–8
  legs per window; the short, safe combos left are priced near $1.
- Every leg the filter dropped won. Without the filter the bot would probably have made
  about $4–7 (11-loss-study.md, "First afternoon live").
