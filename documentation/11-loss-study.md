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
  *Corrected Dec 14 (12-five-studies.md):* crypto legs alone fail half as often at night
  (0.10% vs 0.20%), and weekday combos lose twice as often as weekend ones. With the live
  filter on, night and day are the same.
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

## Follow-up: entry chance × shakiness (Dec 14)

Each leg is split by its entry chance and by how far it dipped in the minute before entry.
There are 96,699 legs, 206 of which lost.

| Entry chance | Minute before entry | Share of legs | Lost | Fail rate | Share of losses |
|---|---|---|---|---|---|
| 98–99% | steady (stayed ≥ 98%) | 1.6% | 9 | 0.60% | 4.4% |
| 98–99% | dipped to 90–98% | 5.9% | 43 | 0.75% | 20.9% |
| 98–99% | dipped below 90% | 5.7% | 78 | **1.41%** | **37.9%** |
| 99–99.9% | steady | 30.6% | 22 | **0.07%** | 10.7% |
| 99–99.9% | dipped to 90–98% | 15.8% | 35 | 0.23% | 17.0% |
| 99–99.9% | dipped below 90% | 7.5% | 19 | 0.26% | 9.2% |
| 99.9%+ | steady | 28.5% | 0 | 0.00% | 0% |
| 99.9%+ | dipped to 90–98% | 3.7% | 0 | 0.00% | 0% |
| 99.9%+ | dipped below 90% | 0.7% | 0 | 0.00% | 0% |

**What this shows:**
- **99.9%+ legs never lost** (0 of 31,847), even after a dip. Don't drop them.
- **98–99% legs are risky even when steady** (0.60%, 9× a steady 99–99.9% leg).
- **For 99–99.9% legs, a dip triples or quadruples the risk** (0.07% → 0.23–0.26%).

**Combined rules** (same simulation as above: EV at fair + 1.35¢, and at + 5¢):

| Rule | Bets | 1 loss per (all / first 60% / last 40%) | EV | EV at +5¢ |
|---|---|---|---|---|
| Bot as it is | 7,808 | 44 / 53 / 36 | 2.47% | 0.47% |
| A: drop legs that dipped below 98% | 4,085 | 227 / 332 / 174 | 2.58% | 1.34% |
| B: A, but keep 99.9%+ legs | 4,161 | 219 / 288 / 179 | 2.58% | 1.37% |
| **C: drop legs under 99%; drop legs under 99.9% that dipped below 98%** | 3,717 | **372 / 558 / 292** | 2.52% | **1.76%** |
| D: as C, with the dip line at 95% | 4,624 | 257 / 570 / 168 | 2.63% | 1.62% |
| E: as C, with the dip line at 90% | 5,115 | 142 / 177 / 117 | 2.42% | 1.45% |
| MIN_PROB 0.99 only | 5,777 | 116 / 126 / 105 | 2.37% | 1.23% |

**Rule C** has the fewest losses and the best EV at weekday-style premiums. It rests on only
10 losses, so the exact rate is uncertain.

## Built: shaky-leg filter (Dec 14), off by default

**Code:** branch `shaky-leg-filter`, pull request
[#1](https://github.com/Stevierajesh/kalshi-bot/pull/1). It's not merged, so it isn't
deployed.

**How it works:**
- 60 seconds before entry, the bot scans the window's markets and reads them once a second
  until entry, keeping each side's lowest price.
- At entry, it drops legs that went below `SHAKY_BELOW`, unless they're at
  `SHAKY_EXEMPT_ABOVE` or more.
- New bot state `watching`; `make stop` and deploys treat it as busy.
- Dropped legs are logged (`shaky ...: dropped`, plus a `shaky` event), and the settings
  are shown on the dashboard.
- 6 new tests; 40 pass, on GitHub too.

**Settings for rule C** (add to `.env.live` on the VM after merging):

```
MIN_PROB=0.99
SHAKY_BELOW=0.98
SHAKY_EXEMPT_ABOVE=0.999
```

**One difference from the backtest:** live readings are true mid-prices once a second. The
backtest used 1-minute candle extremes, which dip deeper, so live may drop slightly fewer
legs than the backtest did.

## Live check and switch-on (Dec 14)

**Read-only live check, before the 12:44 PM entry:**
- 59 seconds of watching, 58 price reads, no errors.
- 18 legs qualified at 98%+. **1 was dropped:** COPPER NO, 98.0% at entry but 81% during
  the previous minute. It settled NO, so it would have won this time.
- The other 17 were steady (most never went below 99.6%).

**Switched on for the 9 PM run:**
- PR #1 merged; the deploy (`e6da36c`) restarted only the dashboard.
- `.env.live` on the VM and the laptop got `MIN_PROB=0.99`, `SHAKY_BELOW=0.98` and
  `SHAKY_EXEMPT_ABOVE=0.999`.

## First afternoon live, and a looser cutoff (Dec 14 evening)

**What happened live** (bot started early, at 1:02 PM ET, filter on):
- 34 entry windows to 2:29 AM: **3 bets, all won, +$0.32**. Every other window got quotes
  of 99.3¢–100¢, above the 99¢ limit, so the bot walked away.
- The filter dropped 1–8 legs per window (104 in all). The safe short combos that remain
  are priced by market makers at 2–6¢ above the bot's fair, far above the 1.35¢ the
  backtest assumes. Fills only came on 11–18-leg combos.

**Counterfactual: the same windows without the filter.** Every one of the dropped legs
won (results checked on Kalshi). The price of the bigger combos is unknown; it was
estimated as the real quote × each dropped leg's chance:

| Assumed price | Bets | Profit since 1 PM |
|---|---|---|
| Actual, filter on | 3 | +$0.32 |
| No filter, at the estimate | 28 | +$10.54 |
| No filter, estimate + 0.5¢ | 22 | +$6.87 |
| No filter, estimate + 1¢ | 15 | +$4.29 |

So the filter cost roughly $4–7 this afternoon. That's one lucky sample of 34 windows: no
shaky leg failed, and one failure would have cost more than the whole gain.

**Cutoff sweep** (`python -m bt.filter_sweep`, 108 days, 10,071 windows, `MIN_PROB=0.99`,
legs at 99.9%+ exempt, premium 3¢):

| Drop a leg if it dipped below… | Bets | Losses | 1 loss every… | Older 60% | Newer 40% |
|---|---|---|---|---|---|
| No filter | 3,163 | 26 | 122 | 1 in 129 | 1 in 118 |
| 90% | 2,740 | 19 | 144 | 1 in 197 | 1 in 125 |
| 93% | 2,571 | 11 | 234 | 1 in 911 | 1 in 166 |
| 95% | 2,371 | 9 | 263 | 1 in 830 | 1 in 193 |
| **97%** | **2,026** | **4** | **506** | 1 in 683 | **1 in 448** |
| 98% (live) | 1,745 | 4 | 436 | 1 in 543 | 1 in 400 |

- **97% beats 98%:** about 16% more bets for the same 4 losses, in both halves.
- 93–95% look good overall, but in the newer 40% of days they lose about twice as often
  as 98%, so they don't hold up.
- 90% and looser bring most of the losses back.
- Of the 104 legs dropped live, 23 dipped no lower than 97% (would be kept at 97%), 48 no
  lower than 95%.
- Few losses per row (1–10): read it as a direction, not a precise rate. Bet counts are
  high for every row, because live markups on filtered combos were often above 3¢.

**Per 24 hours** (all-in compounding, a loss counts as −100%):

| | 98% | 97% |
|---|---|---|
| Median day, 3¢ premium | +2.6% (2–3 bets) | **+3.7%** (3 bets) |
| Median day, 5¢ premium | 0% (no bets) | 0% (no bets) |
| Days with a loss | 4 of 108 | 4 of 108 |
| Live Dec 14, 1 PM → 2:30 AM | +2.7% (3 bets) | about +3–4% (estimate) |

The mean day is much higher, but a few days with hundreds of cheap bets inflate it; the
median is the honest figure. A loss comes about once a month and, at `BET_FRACTION=1.0`,
takes most of the balance, so a month's result depends mostly on when that loss lands.

**Recommendation:** `SHAKY_BELOW=0.97`, everything else unchanged. Offered to the owner;
not applied yet.

## Can the $44 night be recreated with a looser filter? (Dec 14, late)

**The $44 night (Dec 13→14) ran with:**
- `MIN_PROB=0.98`, no shaky-leg filter;
- 100% stakes below $45.20 (50% above), `MAX_STAKE=100`;
- cash-out at 50% on 10 checks.

It made 31 bets and went $23.44 → $44.22, before the NEAR loss took it to $1.94.

**Every setting across 108 nights** (9 PM–8 AM, real-price model from 12-five-studies.md,
100% stakes, 200 resamples of the quote draws):

| `MIN_PROB`, `SHAKY_BELOW` | Bets / night | Nights with a loss | Nights +50% or more | EV / bet |
|---|---|---|---|---|
| 0.98, off (the $44 night) | 24 | 37% | 39% | +0.2% |
| 0.98, 0.80 | 20 | 30% | 28% | +0.3% |
| 0.98, 0.90 | 16 | 19% | 18% | +0.65% |
| 0.98, 0.95 | 11 | 13% | 4% | +0.6% |
| 0.98, 0.97 | 7 | 4% | 0.3% | +1.1% |
| 0.99, off | 12 | 8% | 1% | +1.1% |
| 0.99, 0.90 | 8 | 4% | 0.1% | +1.3% |
| 0.99, 0.98 (live) | 3 | 0.9% | 0% | +1.3% |

**What it shows:**
- **The growth and the losses come from the same legs.** The $44 night was a good draw from a
  setup that loses on about 2 nights in 5. At 100% stakes, a week without a loss night
  happens about 4% of the time.
- **The loosest filter that still gives $44-like nights** is `MIN_PROB=0.98` with
  `SHAKY_BELOW=0.90` (and `SHAKY_EXEMPT_ABOVE=0.999`). That's about 16 bets a night and a
  +50% night about 1 time in 5. But about 1 night in 5 also has a loss.
- **`MIN_PROB=0.99` is what limits growth.** Its combos are quoted near $1, so few quotes come
  in at or under 99¢.
- **Stake size changes the outcome more than the filter does.** At 25% stakes, a loss costs a
  quarter of the balance.
- **Not applied.** The safe way to try 0.98 / 90% is a new shadow experiment
  (14-shadow-trading.md).
