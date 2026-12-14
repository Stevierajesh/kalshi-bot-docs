# What causes losses? (leg-level study, Dec 14)

**Code:** `backtest/bt/loss_study.py`. Run it with `python -m bt.loss_study --out out/loss_study`.
Full numbers are in `backtest/out/loss_study/results.json`.

**Data:** 108 days, 10,129 windows, 10,071 combos and 96,699 legs.
- Legs are chosen with the bot's own functions.
- Each leg is measured only from what was knowable at entry: the 1-minute candles for the
  5 minutes **before** :14:00.
- Rules were checked separately on the first 60% of days and the last 40% (split on
  Oct 31).

**Baseline:** legs fail 0.21% of the time. Combos lose 1.9% of the time, which is
**1 loss every 44 bets** (1 in 36 in the recent 40%).

## What predicts a losing leg

| Signal (known at entry) | Legs | Fail rate | Share of all losses |
|---|---|---|---|
| Stayed ≥ 98% for the whole minute before entry | 60% | **0.05%** | 15% |
| Dipped below 98% in that minute | 40% | 0.3–0.9% | **85%** |
| Dipped below 90% in that minute | 14% | 0.6–0.9% | 47% |
| Entry chance 98–99% | 13% | **1.0%** | **63%** |
| Entry chance ≥ 99.9% | 33% | 0.00% | 0% |
| Metals / energy / FX (weekday markets) | 31% | 0.34–0.37% | 50% |
| Crypto | 69% | 0.15% | 50% |
| Spread 1–3¢ at entry | 3% | 0.60% | 9% |

**Other findings:**
- **Hour of day, weekday and volume barely matter.** Night hours are not safer.
- **72% of losing legs** had a warning sign: entry below 99%, or a dip below 90% in the
  minute before entry.
- **Combos with 10 or more legs lose 2.3–3.6% of the time**, against 0.7–1.5% for 2–9
  legs. That's mostly because 10+ legs means weekday commodity and FX legs are included.
- **Last night's NEAR leg** traded at 54–75% in the minute before entry. Every "shaky
  leg" rule would have dropped it.

## Rules tested

EV is per bet at fair + 1.35¢. "1 loss per" is the number of bets per losing bet.

| Rule | Bets | 1 loss per (all / first 60% / last 40%) | EV per bet | EV at +5¢ premium |
|---|---|---|---|---|
| Bot as it is | 7,808 | 44 / 53 / 36 | 2.47% | 0.47% |
| Drop legs that dipped below 90% in the minute before entry | 6,330 | 73 / 109 / 51 | 2.81% | 1.24% |
| **Drop legs that dipped below 98% in the minute before entry** | 4,085 | **227 / 332 / 174** | 2.58% | 1.34% |
| **MIN_PROB 0.99 + drop legs that dipped below 95%** | 4,603 | **256 / 568 / 166** | 2.61% | 1.61% |
| Drop legs whose 5-minute low was below 80% | 3,969 | 248 / 289 / 216 | 2.61% | 1.44% |
| MIN_PROB 0.99 alone | 5,777 | 116 / 126 / 105 | 2.37% | 1.23% |
| Max 6 legs | 2,596 | 84 / 84 / 82 | 0.70% | 1.42% |
| Crypto legs only | 4,315 | 74 / 82 / 56 | 0.72% | 1.45% |

## Takeaways

- **The "shaky leg" rules cut losses by about 5×.** That's 1 loss per ~230 bets instead
  of 44, with the same or better EV per bet, and it held on both halves of history. They
  also take about half as many bets, partly because the 99¢ ceiling blocks the safer,
  pricier combos.
- **With 100% stakes, the bets between losses is what decides survival,** so this is the
  biggest lever found so far.
- **Capping the number of legs doesn't help.** It lowers EV and only modestly reduces
  losses. Which legs are in the combo matters more than how many.
- **Caveats:**
  - The strict rules rest on only 18 losses, so 1 in 227 is uncertain (roughly 1 in
    140–380).
  - Candle mid-lows are approximate, at 1-minute resolution.
  - Combo premiums are modelled, not historical.
- **To use this live:** the bot would need each leg's prices over the minute before
  entry. It could start watching at :13:00, or read 1-minute candles at :14:00. Not built
  yet.
