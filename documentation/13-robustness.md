# Robustness: look-ahead audit, uncertainty, bankroll survival, prospective test (Dec 14)

These are follow-ups to 12-five-studies.md, in the owner's priority order.

| # | Study | Result |
|---|---|---|
| 1 | Audit candle timestamps for look-ahead bias | **Clean.** Candles are labelled by the end of their minute, and nothing the backtest reads at entry comes from after entry. Five independent tests agree. |
| 2 | Uncertainty with correlated outcomes | **Live rule:** EV per bet **+1.38%, 95% interval +0.94% to +1.83%**. The chance the edge is ≤ 0 is under 0.2%. **Old strategy:** −0.17% (−0.61% to +0.27%). Bets per day is the big unknown: 2.9–10.8. |
| 3 | Drawdown and survival under adverse conditions | **At $12 with today's sizing (100% below $45.20): about a 1 in 5 chance of being wiped out within 90 days**, even with no adverse change. At 25% stakes, ruin is about 0% in every scenario tried, but the upside is smaller. |
| 4 | Collect prospective RFQ data to validate the pricing model | **Built and pre-registered.** The model and its pass/fail tests were frozen and committed before any new data was seen. About 300 new windows are needed: roughly a week of nightly runs. |

**Code:** `backtest/bt/audit.py`, `bt/robustness.py` and `bt/prospective.py`. The frozen
model is `backtest/prospective/model-frozen-20261214.json`. Results are in
`backtest/out/audit/` and `backtest/out/robustness/`.

## 1. Look-ahead audit

**The concern:** each Kalshi candle carries one timestamp. If that timestamp marks the
*start* of its minute, the backtest's "entry" candle (timestamp = close − 60 s) would really
cover the final minute. The backtest would then be reading the future.

| Test | What it checks | Result |
|---|---|---|
| A. Volume vs trade prints | Kalshi's public trades for the final 75 s of 1,859 markets, against the candle volumes | Candle stamped at close = the final minute's trade volume **in 1,794 of 1,794** markets that traded. The entry candle matched it in only 8. No candle is stamped after close. **So candles are end-labelled.** |
| B. Price range | Do trades after entry fall outside the entry candle's range? | Trades in the 15 s **before** entry: **0.0%** outside (0 of 202,609). Trades **after** entry: **40%** outside. The entry candle holds nothing from after entry. |
| C. Live bot vs history | The bot's own logged chance at :14:00 vs the historical entry candle, and vs the candle one minute later | 1,434 legs. The entry candle is closer **459 times; the later candle 6 times** (the rest tie). Median gap 0.05¢. |
| D. Code re-derivation | Every candle read by the entry quote and the pre-entry features (`low1`, `low5`, volume), re-derived for 143,121 markets | **0** candles ending after entry. |
| E. Spot prices (Coinbase) | Which candle gives the spot price at entry | **20,000 of 20,000** sampled legs use the candle that starts 60 s before entry. Its close is the price at entry. |

**Other biases checked (not about timestamps):**
- **The strike-volatility feature** uses only strikes up to the current window's own strike,
  which is known at the window's open.
- **Rule C and the 97/98% cutoffs were chosen on the same 108 days.** That's in-sample
  selection. The older-60% / newer-40% split is the check, and the rules held in both halves.
- **The price model was fitted on live quotes from Dec 10–14,** which overlap the last 4 days
  of history. Dropping Dec 10–13 from history doesn't change the result: live rule +1.39%
  per bet, against +1.38% with them.
- **Windows with a voided leg are dropped.** That's rare, and the live bot would have avoided
  them too.

## 2. Uncertainty with correlated outcomes

### How correlated are the outcomes?

| Check | Result | Meaning |
|---|---|---|
| Combos with 2+ failed legs | **13 observed vs 2.4 expected** if legs were independent | Legs inside a combo fail together about 5× more than chance. One price move can sink several legs at once. |
| Combo loss rate right after a losing window | 1.06% (189 cases) vs 1.9% overall | Losses don't run on from one window to the next. |
| Losses per day (old leg set) | mean 1.77, variance 2.71, **dispersion index 1.54**, worst day 8 | Some days are clearly worse than others. |
| Day blocks vs week blocks in the bootstrap | Almost the same intervals | The correlation lasts within a day, not across days. |

**A correction to 06-backtest.md.** It says legs fail together *less* than independence
predicts (10 vs 14.7). That figure took each leg's own price as its failure chance, which
overstates leg risk about 2.5×. **Using the real failure rates, legs fail together more than
independence predicts, not less.** The backtest's combo results are unaffected, because they
use the real joint outcomes.

### Confidence intervals

The bootstrap resamples three things at once:
- **whole days** of history, which keeps every within-day correlation;
- **the 193 live windows** the price model is built from;
- **the fill rate**, drawn from a Beta distribution fitted to 66 fills in 70 attempts.

| Leg set | EV per bet (95% interval) | EV per day, % of one stake | Bets per day | 1 loss every… bets | Chance EV ≤ 0 |
|---|---|---|---|---|---|
| Old (no filter) | **−0.17%** (−0.61 to +0.27) | −9% (−32 to +13) | 51 (45–57) | 40 (34–47) | **77%** |
| **Live rule C** | **+1.38%** (+0.94 to +1.83) | **+8.5%** (+3.6 to +16.2) | 6.3 (2.9–10.8) | 423 (215–938) | **< 0.2%** |
| 97% cutoff | +1.45% (+1.14 to +1.84) | +12.1% (+6.2 to +20.6) | 8.5 (4.4–13.4) | 499 (286–1,121) | < 0.2% |

**Where the uncertainty comes from (live rule):**

| Source resampled | EV per bet | EV per day | Bets per day | 1 loss every… |
|---|---|---|---|---|
| History only | 1.20–1.53% | 7.7–10.5% | 6.2–7.1 | **239–924** |
| Price model only | 0.97–1.86% | **3.6–17.3%** | **3.0–11.5** | 339–484 |
| Bets treated as independent (naive) | 1.03–1.74% | | | |

**What it shows:**
- **The live rule's edge is very likely positive.** Even the low end (+0.9% per bet) is
  positive.
- **Bets per day are uncertain** (3 to 11), because the live quote sample is small. That's
  what study 4 measures.
- **Loss frequency is uncertain** (1 loss per roughly 200 to 900 bets), because history has
  so few losses.
- **Correlation widens the EV interval by about 30%** against the naive version. That's real,
  but it doesn't change the conclusion.
- **The old strategy has no edge:** about a 3 in 4 chance its true EV is ≤ 0.

## 3. Drawdown and bankroll survival under adverse conditions

**How the paths are built:** 1,000 paths of 90 days, each made of resampled historical days.
- Each path uses its own resampled set of live quotes, so price-model uncertainty is included.
- Each window: a quote is drawn, the bot bets if the quote is ≤ 99¢, and the fill succeeds
  94.3% of the time.
- The stake follows the sizing rule. Fees are rounded up per order.
- **Ruin** means the stake falls below $1.

**Adverse scenarios:**
- quotes 0.5¢ dearer;
- 2× or 4× the losses (extra losses added at random);
- fills 80%;
- only weekday days;
- only the newest 40% of days;
- all of these together: 0.5¢ dearer, 2× losses, 80% fills, newest days.

### Live rule, starting at $12.06 (today's balance)

| Scenario | Sizing | Ruin by day 30 | Ruin by day 90 | ≥ 50% drawdown | Day 90: 5th pct / median / 95th pct |
|---|---|---|---|---|---|
| Base | **live: 100% < $45.20, 50% above, $100 cap** | **20%** | **21%** | 50% | $0 / $456 / $1,116 |
| Base | 50% | 0% | 0.1% | 60% | $41 / $322 / $898 |
| Base | **25%** | **0%** | **0%** | **1%** | $24 / $70 / $272 |
| Base | 10% | 1%* | 2%* | 0% | $13 / $19 / $31 |
| Quotes 0.5¢ dearer | live | 13% | 17% | 39% | $0 / $136 / $592 |
| Quotes 0.5¢ dearer | 25% | 0% | 0% | 0.5% | $14 / $32 / $86 |
| 2× losses | live | 36% | 38% | 74% | $0 / $242 / $919 |
| 2× losses | 25% | 0% | 0.1% | 9% | $14 / $51 / $191 |
| 4× losses | live | **61%** | **69%** | 94% | $0 / $0 / $571 |
| 4× losses | 25% | 1% | 9% | 42% | $4 / $22 / $108 |
| Fills 80% | live | 19% | 20% | 48% | $0 / $396 / $1,072 |
| Weekdays only | live | 25% | 25% | 59% | $0 / $436 / $1,057 |
| Newest 40% of days | live | 31% | 34% | 64% | $0 / $160 / $999 |
| Newest 40% of days | 25% | 0% | 0.1% | 3% | $11 / $36 / $351 |
| **All adverse together** | live | 30% | **40%** | 63% | $0 / $20 / $371 |
| **All adverse together** | **25%** | **0%** | **0%** | 5% | $9 / $17 / $50 |

\*At 10%, "ruin" here means the stake fell below $1 after a loss (10% of $10). It's an
artifact of the small balance, not a real wipe-out.

### Live rule, starting at $100

| Scenario | Sizing | Ruin by day 90 | ≥ 50% drawdown | Median max drawdown | Day 90: 5th pct / median |
|---|---|---|---|---|---|
| Base | live | 0% | 22% | 20% | $385 / $813 |
| Base | 25% | 0% | 0.5% | 25% | $213 / $570 |
| 4× losses | live | **13%** | 74% | 64% | $0 / $418 |
| 4× losses | 25% | 0% | 38% | 44% | $58 / $236 |
| All adverse together | live | 2% | 47% | 43% | $52 / $210 |
| All adverse together | 25% | 0% | 3% | 25% | $82 / $162 |

**The 97% cutoff** behaves almost the same, a little better: at $12.06 with live sizing, ruin
is 15% by day 90 in the base case and 38% with all adverse together. At 25%, it's 0% in both.

**What it shows:**
- **The danger is the 100% stake below $45.20, not the strategy.**
  - From $12, the first loss takes everything.
  - At about 1 loss per 420 bets and 6–7 bets a day, a loss comes about every two months.
    About 1 path in 5 hits it before the balance reaches the 50% tier.
- **At 25% stakes, ruin is about 0% in every scenario,** including all adverse together.
  The worst ones still lose money:
  - 4× losses: 9% ruin by day 90;
  - all adverse together: a 1 in 5 chance of ending below $12.
- **From $100,** live sizing ends higher than 25% (median $813 vs $570 at day 90), but it has
  about 40× the chance of a 50% drawdown (22% vs 0.5%).
- **Medians like "$12 → $456" depend on the pricing model**, which rests on few quotes. Treat
  them as an upper scenario, not a forecast. The 5th-percentile column is the honest worst
  case.
- **Suggestion for the owner:** while the balance is small, a lower `BET_FRACTION` (for
  example `0.25`, with the tiers left as they are or removed) gives up about 85% of the median
  upside ($70 vs $456 at day 90 from $12) in exchange for a near-zero chance of being wiped
  out. It's the owner's call; nothing has been
  changed.

## 4. Prospective RFQ data: validating the pricing model

**Collection:** nothing new to build or deploy. Every window, the live bot already logs each
leg's ask and **every quote it receives**, even when it doesn't buy. The shaky-leg filter's
`shaky ... dropped` lines are now parsed too, so dropped legs are left out of the ask
product.

The only step is pulling the journal from the VM (04-cloud.md, "Pulling logs"). That pull was
blocked in this session, so the owner needs to run it, or allow it next time. The journal
keeps everything since Dec 10, but pull it regularly in case it gets rotated.

**Pre-registration:** `python -m bt.prospective freeze` wrote the model, its pass/fail
criteria and the data cutoff (Dec 14, 15:30:38 UTC) to
`backtest/prospective/model-frozen-20261214.json`. It is **committed to git before any new
data was seen**, and `check` never refits.

| Test | Pass if… |
|---|---|
| T1: share of windows with a quote ≤ 99¢ | The model's prediction for those same windows (each from its own ask product) lies inside the observed share's 95% interval. Also reported per ask-product bucket. |
| T2: quote − ask product | The new median is within ±0.5¢ of the frozen median (+0.20¢). The KS distance is reported too. |
| T3: fill rate after an acceptable quote | The 95% interval includes 94.3%, or lies above it. |
| T4: realized return per bet | Reported only, until about 300+ bets. Losses are too rare to test sooner. |

**Sample size:** T1 needs about **300 windows** to tell an 8% bettable share from 4% (95%
confidence, 80% power). That's about a week of 9 PM–8 AM runs (44 windows a night), or 3
days around the clock. `check` reports `enough_data`.

**Self-test:** on the fitting data itself, it correctly finds 0 new windows. With a fake
earlier cutoff (Dec 13, 15:00) it runs end to end on 44 in-sample windows:
- T1: predicted 66.8%, observed 75%, passes;
- T2: median +0.29¢ vs +0.20¢, KS p = 0.82, passes;
- T3: 31 of 33 filled, passes.

```bash
cd backtest
gcloud compute ssh ... > ../cloud-logs/kalshi-bot-<date>.txt     # 04-cloud.md, "Pulling logs"
venv/bin/python -m bt.prospective check ../cloud-logs/kalshi-bot-<date>.txt prospective/model-frozen-20261214.json
```

**If it fails:**
- **T1 or T2 fails:** the +1.4% per bet edge, and everything in study 3, is in question. Refit
  the model on the new data, rerun `bt.studies` and `bt.robustness`, and reconsider the
  strategy.
- **T3 fails:** scale the EV per day down by the new fill rate. EV per bet is unaffected.

## How to rerun

```bash
cd backtest
venv/bin/python -m bt.audit --out out/audit                # ~2 min
venv/bin/python -m bt.robustness --out out/robustness      # ~15 min (--boot 500 --paths 1000)
venv/bin/python -m bt.prospective check <new journal> prospective/model-frozen-20261214.json
```
