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

Every combo held to settlement has won so far. **Both losses came from cash-outs on
combos that would have won.**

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
- 28 combos held to settlement and all won. 2 cash-outs and 1 held scare (below).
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

**Lessons:**
- **The loss the backtest predicted happened**: about one real loss every 37 bets, and
  all-in sizing loses everything at once.
- **Weekday nights mean many more legs.** Combined with no premium cap, that gave lower
  fair values and higher premiums than any previous night.
