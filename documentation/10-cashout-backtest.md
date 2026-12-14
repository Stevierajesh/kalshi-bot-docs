# Cash-out rule backtest (Dec 13)

**Question:** over the last 70 days, should the emergency cash-out be removed, or should it
need more checks in a row before it sells?

**Answer:** removing it or making it much stricter both beat the current rule (80%, 2
checks). Under the realistic sale-price model, **no emergency sell** comes out best. If
false alarms keep selling at about 75¢, as both live ones did, every rule ends up within
about ±0.2% of no sell, and the old 90% rule stays clearly worst. Under every sale-price
model, the current rule costs money compared with never selling.

## What was tested

- **Period:** Oct 4 → Dec 13, 2026 (70 days).
- **Main run:** the bot's nightly hours (entries 9 PM–8 AM ET). That's 3,004 windows and
  2,432 bets.
- **Check run:** all hours. That's 6,641 windows and 5,288 bets.
- **Bot rules:** the live bot's own code picks the legs (`MIN_PROB` 0.98).
- **Prices:** combos are priced at fair + 1.35¢ (the live median is about 1.1¢). Quotes
  above the 99¢ ceiling are skipped, as live.
- **Validated against last night:** the model plans 17 bets where the live bot placed 19.
  It reproduces the NEAR trigger at 3:59 AM on Dec 13.

**How the cash-out is replayed:**
- The old backtest only had 1-minute candles, which can't tell "2 checks in a row" from
  "10 in a row". This study downloads Kalshi's public **trade prints** for the final minute
  of every leg that dipped (859 legs at night; 1,846 legs over all hours).
- It then replays the monitor **once per second**, from 8 s after entry to 2 s before
  close, as the bot does.
- A leg's value at each check is its last trade price on our side.
- On a trigger, the combo sells 3 s later (the maker's confirmation time), minus Kalshi's
  fee. Settlement uses the real market results.

## Results: nightly hours, 2,432 bets

"EV/bet" is the average profit per $1 staked. "Total" is the sum over all bets at $1 each.
Multiply the total by 22.60 for a flat $22.60 stake. "Sold winners" are false alarms, and
"Saved losers" are real losses that were cashed out.

**Market-value sale price** (the combo's leg prices at fill time, minus 2¢):

| Rule | Cash-outs | Sold winners | Saved losers | Full losses | EV/bet | Total ($1 bets) | At $22.60/bet |
|---|---|---|---|---|---|---|---|
| **No emergency sell** | 0 | 0 | 0 | 65 | **+3.41%** | **+82.8** | **+$1,872** |
| 80%, 2 checks (**live now**) | 165 | 104 | 61 | 4 | +2.50% | +60.7 | +$1,372 |
| 80%, 5 checks | 133 | 76 | 57 | 8 | +2.65% | +64.3 | +$1,454 |
| 80%, 10 checks | 103 | 52 | 51 | 14 | +2.73% | +66.5 | +$1,503 |
| 80%, 15 checks | 71 | 29 | 42 | 23 | +3.14% | +76.3 | +$1,724 |
| 80%, 20 checks | 53 | 19 | 34 | 31 | +3.23% | +78.5 | +$1,773 |
| 90%, 2 checks (old) | 283 | 219 | 64 | 1 | +1.98% | +48.1 | +$1,087 |
| 50%, 2 checks | 92 | 35 | 57 | 8 | +2.91% | +70.9 | +$1,601 |

- The current rule costs about **0.9% per bet**. That's about **$500 over 70 nights at
  $22.60 a bet, or about $7 a night**, which matches the roughly $7.25 lost on each of the
  two live false alarms.
- Each extra check closes part of the gap. At 20 checks the rule is within 0.2% of never
  selling.
- Both halves of the period show the same order: no sell +3.01% / +3.81%, current rule
  +2.31% / +2.69%.

**Same rules under other sale-price assumptions** (EV/bet):

| Rule | Market −0¢ | Market −5¢ | **Live-like mix** | Every sale at 75¢ | Break-even sale price |
|---|---|---|---|---|---|
| No emergency sell | +3.41% | +3.41% | +3.41% | +3.41% | n/a |
| 80%, 2 checks (live now) | +2.64% | +2.28% | +3.32% | +4.17% | 65¢ |
| 80%, 5 checks | +2.76% | +2.48% | +3.34% | +4.36% | 59¢ |
| 80%, 10 checks | +2.81% | +2.62% | +3.25% | +4.44% | 52¢ |
| 80%, 15 checks | +3.19% | +3.07% | +3.38% | +4.42% | 43¢ |
| 80%, 20 checks | +3.26% | +3.18% | +3.44% | +4.28% | 38¢ |
| 90%, 2 checks (old) | +2.23% | +1.60% | +2.30% | +2.93% | 79¢ |
| 50%, 2 checks | +2.99% | +2.81% | +3.53% | +4.84% | 40¢ |

- **Live-like mix:** a false alarm sells at 75¢ (both live ones did: 76.9¢ and 74.9¢),
  and a real loser sells at market value.
- **Every sale at 75¢** is an upper bound. A combo whose leg is really failing won't fetch
  75¢.
- **Break-even:** the average sale price at which the rule ties with never selling.
- Under the market-value model, real losers sold at about **45¢** on average and false
  alarms at about **53¢**.

## Check run: all hours, 5,288 bets (market-value sale price)

| Rule | Cash-outs | Sold winners | Saved losers | EV/bet | Live-like mix |
|---|---|---|---|---|---|
| No emergency sell | 0 | 0 | 0 | **+3.06%** | +3.06% |
| 80%, 2 checks (live now) | 372 | 229 | 143 | +2.38% | +3.10% |
| 80%, 10 checks | 223 | 102 | 121 | +2.56% | +3.02% |
| 80%, 20 checks | 132 | 43 | 89 | +2.91% | +3.07% |
| 90%, 2 checks (old) | 600 | 452 | 148 | +2.01% | +2.21% |

Same picture: under the market model, no sell is best and each extra check helps. Under
the live-like mix, everything except 90% is within about 0.1%.

## What this means

1. **The current rule (80%, 2 checks) is the worst of the realistic options except the
   old 90%.** Of its cash-outs, 63% sell a combo that would have won.
2. **More checks helps steadily.** 5 and 10 checks recover little; 15–20 checks recover
   most of the gap.
3. **No emergency sell is best or tied-best in every realistic scenario.** It only loses
   if cash-outs reliably fetch more than about 65¢ (current rule) or 38¢ (20 checks), and
   real losers probably don't.
4. **The bigger risk is sizing, not the sell rule.**
   - There were **65 real losses in 2,432 night bets** (97.3% win rate), roughly one every
     37 bets.
   - At the live pace of 17–19 bets a night, that's **a real loss about every second
     night**. The live record of 33 out of 33 wins has been partly luck.
   - With all-in sizing, a real loss without the emergency sell loses the **whole
     stake**. With the current rule it loses on average about 55% (sold at about 45¢).
   - In the compounded simulation from $22.60 (100% stake, 50% from $45.20), **every rule
     ended below $1 within the 70 days** under the central sale model.
   - Removing the emergency sell raises the average return per bet, but it makes each
     loss total. That's only reasonable with a smaller stake per bet.

## Limits

- **Trade prints vs the bot's mid price:** trade prints are a proxy for the bot's mid
  price, and they're a bit jumpier. The model fired once (HYPE, 7:59 AM, Dec 13) where the
  live bot didn't. This slightly overstates triggers for every rule, most of all for few
  checks.
- **Sale prices:** Kalshi publishes no history of combo sale (RFQ) prices, which is why
  the result is shown under several sale models. There are only 2 live data points.
- **Premiums:** the premium is fixed at 1.35¢. Real premiums vary with how long the combo
  is.
- **Settlement payouts** are assumed to arrive within 5 minutes.

## How to rerun

```bash
cd risk-averse/backtest
venv/bin/python -B -m bt.exit_study --days 70 --hours 21-8   # nightly hours
venv/bin/python -B -m bt.exit_study --days 70                # all hours
```

- **Results:** `out/exit-study/results_21_8.json` and `results_all.json`.
- **Trade cache:** trade prints are cached in `data/kalshi.db` (table `exit_trades`), so
  reruns need no network.
- **Variants:** edit `VARIANTS` at the top of `bt/exit_study.py` to try other thresholds
  or check counts.

## Follow-up: cutting false alarms (threshold × checks grid, nightly hours)

Lowering the threshold **and** requiring more checks cuts false alarms far more than
either change alone. The table uses the market-value sale price; "Mix" is the live-like
mix. The current rule sold 104 winners.

| Rule | Cash-outs | Sold winners | Saved losers | EV/bet | Mix | Break-even sale |
|---|---|---|---|---|---|---|
| No emergency sell | 0 | 0 | 0 | +3.41% | +3.41% | n/a |
| 80%, 2 (live now) | 165 | 104 | 61 | +2.50% | +3.32% | 65¢ |
| 70%, 5 | 100 | 46 | 54 | +2.83% | +3.47% | 48¢ |
| 60%, 5 | 84 | 32 | 52 | +3.00% | +3.56% | 40¢ |
| 60%, 10 | 63 | 19 | 44 | +3.18% | +3.49% | 32¢ |
| 50%, 10 | 52 | 12 | 40 | +3.29% | +3.50% | 24¢ |
| 50%, 20 | 28 | 3 | 25 | +3.37% | +3.43% | 11¢ |
| 40%, 20 | 21 | 1 | 20 | +3.39% | +3.42% | 5¢ |

**Both live false alarms replayed** (the model reproduces both triggers to the second):

| Rule | XRP, Dec 12, 9:29 | NEAR, Dec 13, 3:59 |
|---|---|---|
| 80%, 2 | sells | sells |
| 60%, 5 | holds | sells |
| 50%, 10 | **holds** | **holds** |
| 50%, 20 | holds | holds |
| 80%, 20 | holds | holds |

**Takeaways:**
- **50%, 10 checks** cuts false alarms by about 90% (104 → 12), holds both live false
  alarms, and still cashes out 40 of the 65 real losers. It's within about 0.1% per bet of
  no sell.
- The stricter the rule, the more it acts as cheap insurance that rarely fires.
- **Not tested yet:**
  - watching the underlying price against the strike instead of the Kalshi price;
  - selling only part of the position;
  - not entering legs whose underlying sits close to the strike at entry.

## Follow-up: $100 start, 70 nights, compounded

- **Sizing:** the live rule: 100% of the balance below $45.20, 50% from $45.20. Starting at
  $100, that's half the balance per bet.
- **Cap per bet:** each bet is capped in dollars, because uncapped compounding of 2,432
  bets runs into the trillions. Real combo quote size is unknown; live bets so far were
  about $25.
- **Night with the lowest balance:** Oct 4.
- **Range:** 1,000 resamples of the 70 nights.

| Rule | Sale model | Cap | Final | Lowest balance | Real losses / cash-outs | Range (5% / median / 95%) | Chance of ending below $100 |
|---|---|---|---|---|---|---|---|
| 50%, 10 checks | market | $50 | $4,082 | $57 | 65 / 52 | $3,093 / $4,073 / $4,958 | 2% |
| 50%, 10 checks | market | $100 | **$8,007** | $55 | 65 / 52 | $5,713 / $7,962 / $9,768 | 4% |
| 50%, 10 checks | mix | $100 | $8,534 | $55 | 65 / 52 | $6,355 / $8,503 / $10,359 | 3% |
| 80%, 2 checks (live now) | market | $100 | $5,918 | $38 | 65 / 165 | $4,435 / $6,090 / $7,527 | 2% |
| 80%, 2 checks (live now) | mix | $100 | $8,044 | $48 | 65 / 165 | $6,744 / $8,123 / $9,557 | 0% |
| Emergency sell off | market | $100 | $8,232 | $31 | 65 / 0 | $0 / $8,234 / $10,144 | 8% |

**Notes:**
- **What goes wrong:** the bad paths are early real losses that push the balance below
  $45.20, where the bot goes back to staking 100%.
- **Volume:** the model averages about 35 bets a night. The live bot placed 17–19 a
  night on Dec 11–13. If that lower pace holds, the totals are roughly halved.

## Follow-up: $100 start with no stake cap (the bot as it is)

The bot has no maximum stake: it always stakes 50% of the balance once it's $45.20 or
more. On an RFQ, a maker quotes the full size or doesn't quote at all. This run assumes
makers fill bets up to some size L and send no quote above it, so the bot skips that
window. L is unknown; live fills so far were about $25–30.

| Largest bet makers fill | 50%, 10 checks: final | Last bet placed | 80%, 2 checks (live now): final | Last bet placed |
|---|---|---|---|---|
| $50 | $104 | night 0 | $101 | night 1 |
| $100 | $209 | night 1 | $204 | night 7 |
| $250 | $510 | night 2 | $511 | night 8 |
| $500 | $1,009 | night 3 | $1,022 | night 8 |
| $1,000 | $2,005 | night 4 | $2,010 | night 9 |

**Takeaways:**
- **Without a cap, the bot stalls at about twice the makers' limit.** Once half the balance
  is more than makers will fill, every window gets no quote, so it stops betting for the
  rest of the 70 nights. The money is safe, but nothing more is earned.
- **With a cap,** the same rule kept betting all 70 nights: about $8,000 at a $100 cap (see
  the previous section).
- **Speed:** with unlimited fills, the model's stake passes $1,000 by night 4 (50%, 10
  checks) or night 9 (80%, 2 checks). Live growth has been much slower: +$0.47 on
  Dec 12→13.

## Follow-up: which hours work best (new settings, all hours, 70 days)

- **Settings:** 50% / 10 checks; sale price at market value.
- **Method:** each hour (ET entry time) was split into the first and second 35 days, to
  check whether the pattern holds.

| Hours (ET) | Bets | Real losses | EV/bet | 1st half | 2nd half |
|---|---|---|---|---|---|
| **9 PM–8 AM (the schedule now)** | 2,432 | 65 (2.7%) | **+3.29%** | +2.82% | +3.76% |
| 8 AM–9 PM | 2,856 | 85 (3.0%) | +2.59% | +2.93% | +2.25% |
| 9 PM–6 AM | 1,979 | 47 (2.4%) | +3.59% | +2.89% | +4.32% |
| 6 AM–9 AM | 677 | 27 (4.0%) | +1.83% | +2.96% | +0.70% |
| 9 AM–6 PM | 1,952 | 51 (2.6%) | +2.88% | +3.02% | +2.74% |
| 6 PM–9 PM | 680 | 25 (3.7%) | +2.05% | +2.32% | +1.79% |
| All hours | 5,288 | 150 (2.8%) | +2.91% | | |

**Takeaways:**
- **Every block of hours was profitable in both halves.**
- **No single hour is reliably best or worst.** The ranking flips between halves: for
  example, 7 AM was +4.78% then −0.97%, and 11 PM was +0.43% then +4.56%. Each hour has
  only about 110 bets per half, and one real loss moves it by about 0.9%.
- **The current 9 PM–8 AM window is fine,** and 9 PM–6 AM did best in the recent half.
  The night vs day difference (+3.29% vs +2.59%) isn't statistically clear: the loss rates
  were 2.7% vs 3.0%.
- **6–9 AM and 6–9 PM were the weakest blocks** in both halves, but only on about 340
  bets each, so this is a hint, not a finding.
- **Running all day** roughly doubles the number of bets. Daytime (9 AM–6 PM) held about
  +2.7–3.0% in both halves. With the $100 cap, total profit scales with the number of
  bets, so more hours means more money, if daytime makers quote like night-time ones.
  That's untested live.

## Correction: what to expect live (Dec 13)

The backtest's +3.29% per bet assumes makers quote **every** combo at fair + 1.35¢.

**Where the backtest's edge comes from:**
- Most of its edge comes from long, low-fair combos. With fair value below 0.93 (45% of
  combos), they really win **96.7%** of the time.
- Live, makers price those near 98¢, and with no premium cap the bot accepts up to 99¢. At
  those prices they're break-even or worse.

**Calibrated against the 35 live fills (Dec 11–13):**
- Real win rate for combos at those fair values (from 70 days): 98.3%.
- Profit on a win, at the prices the bot actually paid: 1.79%.
- Losses with 50% / 10 checks: about 62% get cashed out at about 45¢, so the average loss
  is about 72% of the stake.
- **Expected profit is about +0.5% per bet, not +3.3%.**

**At a $23.44 stake and about 19 bets a night:**

| | Value |
|---|---|
| Average night | about **+$2.40** |
| Night with no real loss (~72% of nights) | about +$8 |
| Night with one real loss (~25% of nights) | about −$10 |

So the $100 → $8,000 figure is far too optimistic for the live market as it is now.

**To watch:** fills on low-fair combos (fair below 0.95) at 97.5¢ or more lose money on
average. A minimum-edge check in the bot (compare the quote with the real win rate for its
fair value) would avoid them. That's not built.

## Minimum-edge check: built and backtested, not deployed (Dec 13)

**What it does:**
- **Settings:** `WIN_RATE_BY_FAIR` maps a combo's fair price to its real win rate.
  `MIN_EDGE` is the least expected profit per bet to accept.
- **Rule:** a quote is taken only if `win_rate / (cost + fee) − 1 ≥ MIN_EDGE`. This
  lowers the price ceiling below 99¢ combo by combo.
- **Default:** off. With `WIN_RATE_BY_FAIR` empty, nothing changes.
- **Code:** `bot.py` (`expected_win_rate`, `edge_max_cost`, `buy_combo`), `config.py`,
  dashboard, README, and 6 new tests (34 pass).
- **Win table:** from 70 days, all hours, made non-decreasing. The top bucket is capped at
  99.9%:
  `0:0.9584,0.90:0.9707,0.92:0.9719,0.94:0.9748,0.96:0.9818,0.97:0.985,0.98:0.9919,0.99:0.999`

**Backtest (`bt/edge_study.py`):**
- 70 nights, 9 PM–8 AM, with 50% / 10 check exits.
- Maker prices: fair + k × (1 − fair), with k drawn from the 95 live quotes.
- The table is learned on the first 60% of the period and tested on the last 40%.

| Rule | Bets (70 nights) | Real losses | EV/bet, all | EV/bet, held-out test | $/night at a fixed $23.44 |
|---|---|---|---|---|---|
| No check (now) | 1,865 | 50 | +1.31% | +1.70% | +$8.19 |
| Min edge 0% | 1,064 | 32 | +2.37% | +3.05% | +$8.44 |
| Min edge 0.5% | 816 | 25 | +3.05% | +4.04% | +$8.34 |
| Min edge 1% | 648 | 19 | +3.84% | +5.25% | +$8.34 |
| Min edge 2% | 428 | 10 | +6.13% | +6.24% | +$8.79 |

At a fixed stake, the check earns **about the same per night with far fewer bets and
losses**. The gain is in risk.

**Compounded from $23.44** (100% stake, then 50% from $45.20, $100 cap; 2,000 resamples of
the nights):

| Rule | Chance of falling below $5 within 7 nights | Within 30 nights | Median after 30 nights |
|---|---|---|---|
| No check (now) | **52%** | **62%** | $0 |
| Min edge 0% | 44% | 50% | $1 |
| Min edge 0.5% | 39% | 45% | $403 |
| Min edge 1% | 31% | 36% | $644 |
| Min edge 2% | 17% | 19% | $849 |

**Against the 35 real live fills (Dec 11–13):**

| Min edge | Fills that would have passed | Their expected profit per bet |
|---|---|---|
| None (all fills) | 35 | +0.14% |
| 0% | 18 | +0.76% |
| 0.5% | 8 | +1.40% |
| 1% | 3 | +2.52% |
| 2% | 1 | +4.56% |

**Takeaways:**
- **The live bets so far have been about break-even in expectation** (+0.14% per bet).
- **Makers' live prices leave little edge.** A strict check would make the bot bet rarely:
  at 2%, about 1 bet in 2 nights.
- **The bigger risk is the 100% stake below $45.20.** Even with the check, ruin odds stay
  high. A smaller stake fraction is the direct fix.
