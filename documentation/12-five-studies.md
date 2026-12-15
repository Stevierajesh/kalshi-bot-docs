# Five historical studies (Dec 14)

**Questions:**
1. **Strike distance.** How close were losing contracts to their strike before entry?
2. **Time of day.** Are overnight contracts really less likely to fail?
3. **Asset volatility.** Does recent crypto volatility go with settlement failures?
4. **Combos vs singles.** Does combining contracts give better risk-adjusted results?
5. **Execution economics.** Does the historical edge survive real prices, fees and failed fills?

**Short answers:**
1. **Very close.** The median losing crypto leg was 7.5 basis points (bp) from its strike at
   entry, against 22 bp for winners. In 1-minute standard deviations, it was 1.2σ against 2.9σ.
   No leg 50 bp or more away lost (0 of 11,631). Distance overlaps a lot with the existing
   shaky-leg filter, though. On top of that filter, it trims losses but also bets, so it
   doesn't raise profit.
2. **Partly.** Crypto legs fail half as often at night (0.10% vs 0.20%). For whole combos,
   **weekend vs weekday matters more than night vs day.** With the live filter on, night and
   day are the same (0.17% vs 0.18% of combos lost).
3. **No, the reverse.** Legs fail *less* when recent volatility is high. The market already
   prices volatility in: in a jumpy market, a leg only reaches 98% when the price is far from
   the strike. The failures come from quiet markets sitting near the strike. Volatility rules
   add nothing.
4. **No edge either way at real prices.** Singles bought at their ask make about 0% per bet.
   The old unfiltered combos make about −0.2%. Singles carry far less risk per bet (standard
   deviation 3–4.5% against 16%), but neither has a positive Kelly fraction. The only setup
   with a positive edge is the **filtered combo (the live rule)**, and it gets few bets.
5. **The old edge does not survive. The live rule keeps a small one.** Market makers price a
   combo at about the **product of its legs' ask prices** (median +0.2¢), not at the mid-price
   fair value plus 1.35¢ that every earlier backtest assumed. At real prices:
   - **old strategy** (98%+ legs, no filter): **−0.2% per bet**, and −0.6% in the most recent
     40% of days;
   - **live rule C:** **about +1.4% per bet, but only about 7 bets a day.** That's about
     +9% of one stake per day before compounding.

**Code:** `backtest/bt/studies.py` (all five), `bt/fetch_spot.py` (crypto spot prices) and
`bt/live_econ.py` (live quotes and fills from the VM journal). Full numbers are in
`backtest/out/studies/results.json`.

## Data and method

- **History:** 108 days (Jun 14 → Dec 13), 10,071 combo windows and 96,699 legs. These are
  the same windows as the loss study. Legs are chosen by the bot's own functions.
- **Spot prices:** 1-minute Coinbase candles for the 9 crypto assets, 111 days, downloaded
  from Coinbase's public API.
  - **Check:** the Coinbase price at close agrees with Kalshi's settlement on **99.5%** of
    crypto legs (60,644 of 60,922; near-ties excluded).
  - Metals, energy and FX have no free 1-minute source. For those, volatility comes from the
    window-open strikes themselves: each strike is the price when its window opened.
- **Live quotes:** 198 combo windows and 70 fills from the VM journal (Dec 10 → Dec 14,
  10:30 AM ET), with every maker quote. Leg results come from Kalshi's public market data.
- **Three leg sets:**
  - `old`: every leg at 98%+, the bot until Dec 14;
  - `live`: rule C, live since Dec 14. It needs `MIN_PROB` 0.99, and drops legs under 99.9%
    that dipped below 98% in the minute before entry;
  - `97`: the proposed looser cutoff.
- **Fee:** 0.07 × C × P × (1 − P), **rounded up to the cent per order**, at a $20 stake.
  Returns are per dollar spent including the fee, so a loss is exactly −100%.
- **Split check:** older 60% of days vs newer 40% (split on Oct 31).

## 1. Strike distance (crypto legs)

"Distance" is how far the spot price was from the strike at entry, on our side, in basis
points (1 bp = 0.01%). "σ" is distance divided by the past hour's 1-minute volatility.

| | Losers (102) | Winners (66,170) |
|---|---|---|
| Distance at entry, median | **7.5 bp** | 22 bp |
| Distance, 10th–90th percentile | 1.7–26 bp | 7–68 bp |
| Distance in σ, median | **1.2σ** | 2.9σ |
| Closest point in the 5 min before entry, median | **+0.5 bp** (on the strike) | +9 bp |

**Failure rate by distance at entry:**

| Distance | Legs | Lost | Fail rate | Share of losses |
|---|---|---|---|---|
| < 2 bp | 800 | 11 | **1.38%** | 11% |
| 2–5 bp | 2,557 | 22 | 0.86% | 22% |
| 5–10 bp | 8,918 | 30 | 0.34% | 29% |
| 10–20 bp | 17,999 | 22 | 0.12% | 22% |
| 20–50 bp | 24,367 | 17 | 0.07% | 17% |
| ≥ 50 bp | 11,631 | 0 | **0.00%** | 0% |

**By distance in σ:**

| σ | Legs | Fail rate | Share of losses |
|---|---|---|---|
| < 1σ | 6% | 0.84% | 34% |
| 1–2σ | 23% | 0.36% | 53% |
| 2–3σ | 23% | 0.06% | 9% |
| 3–5σ | 29% | 0.02% | 4% |
| ≥ 5σ | 20% | 0.00% | 0% |

**What it shows:**
- **87% of losses were within 2σ of the strike**, though those are only 29% of legs.
- **Half of all losers had touched or crossed the strike** in the 5 minutes before entry.
  These are the same legs the shaky-leg filter sees as price dips.
- Within each entry-chance band, σ still separates risk:
  - **98–99% legs:** 96% of losses were under 2σ (1.15% fail rate).
  - **99–99.9% legs:** 0.30% fail rate under 2σ, 0% at 5σ or more.
  - **99.9%+ legs:** none lost at any distance (0 of 30,199).
- **After the live filter**, the crypto legs it keeps still follow the pattern, but the rates
  are tiny: 0.09% under 2σ, 0.01% at 3–5σ.

**As an extra rule on top of the live filter** (real-price model, see study 5):

| Rule | Bets/day | 1 loss every… (all / older 60% / newer 40%) | EV/bet | EV per day (% of one stake) |
|---|---|---|---|---|
| Live rule | 7.0 | 421 / 548 / 272 bets | +1.38% | **+9.7%** |
| + drop crypto legs under 2σ | 6.1 | 437 / 534 / 309 | +1.37% | +8.3% |
| + drop crypto legs under 3σ | 4.7 | 586 / 833 / 367 | +1.41% | +6.7% |

Distance rules cut losses but cut bets more, so profit per day falls. They're not worth
building while the 99¢ price limit already leaves so few bets. Distance would matter more if
the filter were loosened.

## 2. Time of day

**Leg failure rate, night (9 PM–8 AM ET) vs day:**

| Legs | Night | Day |
|---|---|---|
| Crypto only (same markets every hour) | **0.10%** (0.07–0.14) | **0.20%** (0.16–0.25) |
| All legs | 0.18% (0.14–0.22) | 0.25% (0.21–0.29) |

Ranges are 95% confidence intervals.

**This corrects the loss study.** The loss study found that hour of day barely matters. For
crypto legs it does: night legs fail half as often, and the intervals don't overlap.

**Whole combos, old rule (no filter):**

| Period | Combos | Loss rate (95% CI) | Ask − mid per combo | EV/bet at real prices |
|---|---|---|---|---|
| Night | 4,553 | 1.65% (1.32–2.06) | 2.5¢ | +0.17% |
| Day | 5,518 | 2.10% (1.76–2.52) | 2.4¢ | −0.50% |
| **Weekend** | 3,451 | **1.13%** (0.83–1.54) | **0.9¢** | **+0.34%** |
| **Weekday** | 6,620 | **2.30%** (1.96–2.69) | **3.9¢** | **−0.39%** |
| Weekday night | 2,973 | 1.98% | 4.2¢ | +0.04% |
| Weekend night | 1,580 | 1.01% | 0.9¢ | +0.49% |

**Whole combos, live rule:**

| Period | Combos | Loss rate (95% CI) | EV/bet at real prices |
|---|---|---|---|
| Night | 4,024 | 0.17% (0.08–0.36) | +1.35% |
| Day | 4,895 | 0.18% (0.10–0.35) | +1.42% |
| Weekend | 2,910 | 0.07% (0.02–0.25) | +1.54% |
| Weekday | 6,009 | 0.23% (0.14–0.39) | +1.31% |

**What it shows:**
- **Weekdays are the problem, not daytime.** On weekdays, metal, energy and FX legs join the
  combos. They fail more often, and their wider spreads make combos cost about 4¢ more than
  fair, against 1¢ at weekends.
- **With the live filter on, night and day are the same.** The filter already removes the
  legs that make daytime worse.
- The 9 PM–8 AM schedule is fine, but it isn't what keeps the bot safe.

## 3. Asset volatility

**Crypto legs, by the past hour's volatility** (ranked within each asset):

| Volatility quintile | Legs | Fail rate (95% CI) |
|---|---|---|
| Lowest 20% | 13,259 | **0.20%** (0.13–0.29) |
| 20–40% | 13,255 | 0.17% |
| 40–60% | 13,252 | 0.17% |
| 60–80% | 13,255 | 0.14% |
| Highest 20% | 13,251 | **0.10%** (0.06–0.17) |

**Crypto legs, by the past hour's volatility ÷ the past day's** (is volatility rising?):

| Ratio | Legs | Fail rate |
|---|---|---|
| < 0.6 (unusually calm) | 8,647 | **0.24%** |
| 0.6–0.8 | 18,946 | 0.21% |
| 0.8–1.0 | 16,545 | 0.12% |
| 1.0–1.25 | 10,667 | 0.14% |
| 1.25–1.6 | 6,865 | 0.06% |
| ≥ 1.6 (volatility spiking) | 4,602 | 0.09% |

**All assets**, using the past 4 hours of strike moves: no pattern. Fail rates are 0.19–0.27%
in every quintile and every ratio band. That holds for crypto, metals, energy and FX alike.

**What it shows:**
- **High volatility does not cause failures.** If anything, calm markets fail more often.
- **The reason:** the 98% price already includes volatility. When the market is jumpy, a leg
  only reaches 98% if the price is far from the strike. The dangerous case is a quiet market
  sitting a few bp from the strike (study 1). There, one small move flips the result, and the
  price still says 98–99%.
- **As a rule:** dropping legs whose 4-hour volatility is 1.25× or more their 24-hour level
  changes little. It goes from 1 loss per 421 bets to 1 per 478, but EV per day falls from
  +9.7% to +8.5% of a stake. **Not worth adding.**

## 4. Combos vs singles

For each window, using the same legs:
- **Combo:** buy the combo at the real-price model (study 5).
- **Single, safest:** buy the highest-chance leg that has an ask under $1.
- **Single, cheapest:** buy the leg with the lowest ask (the most return if it wins).
- **Basket:** split the stake over every buyable leg.

All singles are bought at their real historical ask at entry, with the fee.

**Old leg set (98%+, no filter):**

| Strategy | Bets/day | 1 loss every… | EV/bet | SD/bet | Worst day ($1 bets) | Max drawdown ($1 bets) | Kelly fraction |
|---|---|---|---|---|---|---|---|
| Combo, real prices | 55 | 39 | **−0.19%** | 16.2% | −$4.92 | $28.77 | 0 |
| Combo, old assumption (mid + 1.35¢) | 72 | 44 | +2.44% | 15.8% | −$1.83 | $3.61 | 0.50 |
| Single, safest | 91 | 491 | −0.07% | 4.5% | −$1.90 | $7.02 | 0 |
| Single, cheapest | 91 | 112 | −0.11% | 9.5% | −$4.09 | $16.24 | 0 |
| Basket | 91 | 1,404 | −0.21% | 4.1% | −$1.65 | $20.38 | 0 |

**Live leg set (rule C):**

| Strategy | Bets/day | 1 loss every… | EV/bet | SD/bet | Kelly fraction |
|---|---|---|---|---|---|
| **Combo, real prices** | **7.0** | **421** | **+1.39%** | 5.0% | **0.85** |
| Combo, product of asks + median (no lucky quotes) | 0.8 | none in 91 | +1.20% | 0.3% | 1.0 |
| Single, safest | 58.5 | 790 | −0.03% | 3.6% | 0 |
| Single, cheapest | 58.5 | 903 | +0.05% | 3.3% | 0.29 (growth ≈ 0) |
| Basket | 58.5 | 1,264 | −0.03% | 2.8% | 0 |

**Which legs can be bought as singles at all:**

| Entry chance | Ask under $1 | Median ask |
|---|---|---|
| 98–99% | 89% | 99.0¢ |
| 99–99.9% | 60% | 99.9¢ |
| 99.9%+ | **0%** | $1.00 (nobody selling) |

**What it shows:**
- **Singles have no edge.** A leg's ask already matches how often it wins, and the fee takes
  what's left. Their only advantage is lower risk per bet.
- **The safest legs can't be bought alone.** The legs at 99.9% and up, which never lost, have
  no seller under $1. Inside a combo, though, makers will sometimes take them.
- **Combining contracts doesn't create an edge.** Makers price a combo at about the product of
  the legs' asks. That's the same price as buying the singles, compounded.
- **The positive result for the live combo comes from the occasional maker quote under 99¢**
  on a near-certain combo. Without those (the "+ median" row), there's under 1 bet a day.
- **Risk-adjusted:** the live-rule combo is the only setup with a clearly positive Kelly
  fraction. It also needs the fewest bets for the same profit, so it carries the least
  exposure to bad fills.

## 5. Execution economics

### What the live bot actually got (Dec 10 → Dec 14 morning, old leg set)

| | Value |
|---|---|
| Combo windows planned | 198 |
| Executed / no acceptable quote / cancelled / error | 70 / 118 / 4 / 5 |
| Fill rate once an acceptable quote was found | 88.6% (all), **94.3%** after the Dec 11 quote-expiry fix |
| Cheapest quote − the bot's fair (mid), median (10th–90th percentile) | **+3.05¢** (0.5–7.2¢) |
| Cheapest quote − product of the legs' asks, median (10th–90th percentile) | **+0.19¢** (−0.9 to +1.3¢) |
| Fill − product of asks, mean | +0.14¢ |
| Mean fill price | 97.69¢ |
| Win rate needed to break even (fill price + fee) | 97.89% |
| Executed combos that won at settlement | 69 of 70 (98.6%) |
| Mean return per bet if every one had been held to settlement | +0.72% |
| Fees, rounded up per order | 0.21% of stake |

**By number of legs** (cheapest quote, median):

| Legs | Windows | Over mid fair | Over product of asks | Quote ≤ 99¢ |
|---|---|---|---|---|
| 2–6 | 49 | +1.1¢ | +0.4¢ | 49% |
| 7–10 | 64 | +1.4¢ | +0.4¢ | 38% |
| 11+ | 84 | **+5.8¢** | +0.1¢ | 76% |

**By the legs' ask product** (cheapest quote, with 4 stale outliers dropped):

| Ask product | Windows | Quote − product, median | Quote ≤ 99¢ |
|---|---|---|---|
| < 97¢ | 27 | +0.7¢ | 100% |
| 97–98¢ | 43 | +0.8¢ | 81% |
| 98–99¢ | 58 | +0.2¢ | 62% |
| 99–99.5¢ | 21 | +0.1¢ | 29% |
| ≥ 99.5¢ | 44 | 0.0¢ | **9%** |

**Stale quotes.** 4 quotes were more than 4¢ under the ask product. 3 of them were cancelled
by the maker or errored. One was a 27.9¢ quote on a combo that went on to lose.
**Quotes far below the asks are not real opportunities**, so the model leaves them out.

**Key finding:** the "premium" the bot logs (quote − fair) is mostly the legs' bid–ask spread.
The bot's fair uses mid-prices. Makers charge each leg's ask, and on 11+ leg weekday combos
the half-spreads add up to about 6¢. **Relative to the asks, makers charge almost nothing
extra.**

### Price model used for history

- **Cheapest quote** = product of the legs' historical asks at entry (from the candles) + a
  residual. The residual is drawn from the live windows with a similar ask product.
- A quote above 99¢ means no bet. A fill succeeds 94.3% of the time.

**Checks against reality:**
- On the 153 live windows that are also in the database, the live quote minus the historical
  ask product has a median of **+0.23¢**. The model says 89 windows could be bet; live, 79
  were. So the model is slightly optimistic.
- For the live rule, the model says 8.0% of windows can be bet. **On the Dec 14 afternoon it
  was 3 of 34 windows (8.8%).**

### Results: does the edge survive?

EV per day is the sum of each day's returns, as a % of one stake (flat stakes, no compounding).

| Leg set | Price model | Windows bet | Bets/day | 1 loss every… (all / older 60% / newer 40%) | EV/bet (all / newer 40%) | EV/day |
|---|---|---|---|---|---|---|
| old | mid + 1.35¢ (**old backtest**) | 78% | 72 | 44 / 53 / 36 | +2.44% / +3.02% | +176% |
| old | mid + 3¢ | 53% | 50 | 36 / 40 / 33 | +1.65% / +1.84% | +82% |
| old | product of asks | 70% | 65 | 39 / 45 / 34 | −0.11% / −0.47% | −7% |
| old | **real prices** (asks + live residual, 94% fills) | 56% | 52 | 39 / 45 / 34 | **−0.19% / −0.60%** | **−10%** |
| live | mid + 1.35¢ (old backtest) | 42% | 34 | 372 / 558 / 292 | +2.49% / +2.80% | +86% |
| live | product of asks | 2.2% | 1.8 | 199 / 176 / none | +0.69% / +1.07% | +1.3% |
| live | **real prices** | **8.0%** | **6.6** | 421 / 548 / 272 | **+1.38% / +1.16%** | **+9.2%** |
| 97 | **real prices** | 10.0% | 8.6 | 497 / 622 / 334 | +1.48% / +1.27% | **+12.6%** |

**Where the old edge went:** for unfiltered combos priced at their ask product, the win rate
matches the price in every price band. Examples: 97–98¢ combos won 98.3%, 98–99¢ combos won
98.2%, and 96–97¢ combos won 96.2%. **Kalshi's asks are fair prices. The edge the old
backtests found came from pricing at mid.**

### What this means

- **The old strategy had no real edge.** That's every leg at 98%+, the bot until Dec 14. The
  live record fits this: +0.72% per bet over 70 fills, with 1 loss. The model expected
  −0.2%. One loss more or less swings that by about 1.4%, so the two agree.
- **The live rule has a small edge, and a narrow one.** It comes from makers sometimes quoting
  a near-certain combo (most legs at 99.9%+) at 97–99¢. Expect about 7 bets a day, about +1.4%
  each, and a loss about every 2 months. That's an expected +9% of one stake per day.
  - This rests on few live windows with an ask product of 99.5¢+ (44, of which 4 were under
    99¢), so treat it as a direction.
  - Without those quotes, it's under 2 bets a day.
- **The 97% cutoff** gives about 30% more bets and profit for the same rate of losses. That
  agrees with the cutoff sweep in 11-loss-study.md.
- **Fees are small** at these prices: 0.21% of stake, though rounding up per order matters on
  small stakes.
- **Failed fills** (5.7% after the fix) cost little, because a failed fill is a missed bet,
  not a loss.
- **Don't relax the 99¢ limit to get more bets.** At ask-product prices, most extra bets have
  zero or negative EV, and each loss still costs the whole stake.

## Limits

- Live quote data covers 5 days and the old leg set only. The live rule's behaviour is checked
  against 34 windows on Dec 14.
- Historical asks come from 1-minute candle closes. Live asks are read at :14:00 exactly.
- Spot distance is crypto only. Coinbase is close to Kalshi's settlement index, but not the
  same.
- Loss counts under the live rule are tiny (1–2 expected per 100 days). "1 loss every 421
  bets" could easily be 1 every 200 or 1 every 1,000.

## How to rerun

```bash
cd backtest
venv/bin/python -m bt.fetch_spot          # Coinbase 1-min candles into data/spot.db (resumable)
venv/bin/python -m bt.live_econ ../cloud-logs/<latest>.txt out/studies/live_windows.json
venv/bin/python -m bt.studies --out out/studies    # ~1 min; writes out/studies/results.json
```
