"""
Minimum-edge check study: should the bot refuse combo quotes that are priced
above what combos like it really win?

  win table   real win rate by combo fair value, learned on the FIRST 60% of the
              period (pool-adjacent-violators, so it never falls as fair rises)
  edge        win_rate(fair) / (price + fee) - 1; a quote is taken only if
              edge >= MIN_EDGE (and price <= 99c, as now)
  prices      'live': price = fair + k * (1 - fair), with k drawn from the live
              bot's own quotes (data/live_maker_k.json, from the cloud logs);
              'old': fair + 1.35c (the earlier backtest's assumption)
  exits       50% / 10 checks, replayed second by second (bt.exit_study)

Results are shown for the held-out LAST 40% (never used to build the table)
and for the whole period.

  python -m bt.edge_study --days 70 --hours 21-8
"""
import argparse
import json
import os
import random
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from . import db
from . import exit_study as E
from .botlink import C
from .execution import fee_per_contract
from .strategy import collections_from_db, load_windows, market_index, plan_window

BINS = [0.0, 0.90, 0.92, 0.94, 0.95, 0.96, 0.97, 0.98, 0.99, 1.0001]
MIN_EDGES = [None, 0.0, 0.005, 0.01, 0.02]   # None = no check (the bot now)
K_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "live_maker_k.json")


def win_table(samples):
    """[(lower_edge, win_rate)] from (fair, won) pairs, made non-decreasing."""
    groups = []
    for a, b in zip(BINS, BINS[1:]):
        xs = [won for f, won in samples if a <= f < b]
        if xs:
            groups.append([a, sum(xs), len(xs)])
    i = 0
    while i < len(groups) - 1:  # pool adjacent violators
        if groups[i][1] / groups[i][2] > groups[i + 1][1] / groups[i + 1][2]:
            groups[i][1] += groups[i + 1][1]
            groups[i][2] += groups[i + 1][2]
            del groups[i + 1]
            i = max(0, i - 1)
        else:
            i += 1
    return [(round(a, 4), round(w / n, 4), n) for a, w, n in groups]


def lookup(table, fair):
    rate = table[0][1]
    for a, r, _ in table:
        if fair >= a:
            rate = r
    return rate


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=float, default=70)
    ap.add_argument("--hours", default="21-8")
    ap.add_argument("--stake", type=float, default=23.44)
    args = ap.parse_args(argv)
    con = db.connect()
    fetched = {r[0] for r in con.execute("SELECT close_ts FROM windows_fetched")}
    end = max(fetched)
    tz = ZoneInfo("America/New_York")
    a, b = (int(x) for x in args.hours.split("-"))
    def in_hours(w):
        h = datetime.fromtimestamp(w.entry_ts, tz).hour
        return (a <= h < b) if a < b else (h >= a or h < b)
    ws = [w for w in load_windows(con, start=end - int(args.days * 86400), end=end)
          if w.markets and w.close_ts in fetched and in_hours(w)
          and sum(m.quote is not None for m in w.markets) >= 0.9 * len(w.markets)]
    colls = collections_from_db(con)
    api = E.Api()
    ks = json.load(open(K_PATH))
    combos = []
    for w in ws:
        p = plan_window(w, colls)
        if p.kind != "COMBO":
            continue
        mk = market_index(w)
        if any(mk[l.market_ticker].result not in ("yes", "no") for l in p.legs):
            continue
        won = all(mk[l.market_ticker].result == l.side for l in p.legs)
        k = random.Random(f"k-{w.close_ts}").choice(ks)   # same draw for every rule
        prices = {"live": round(p.fair + k * (1 - p.fair), 3), "old": round(p.fair + E.PREMIUM, 3)}
        paths = None
        if min(prices.values()) <= C.MAX_COMBO_COST:
            paths = {l.market_ticker: (E.Path(E.fetch_trades(api, con, l.market_ticker, w.close_ts), l.side, l.price)
                     if E.dips_in_candle(mk[l.market_ticker], l.side, E.CANDIDATE_BELOW) else None) for l in p.legs}
        combos.append((w, p, mk, paths, won, prices))
    cut = int(len(combos) * 0.6)
    table = win_table([(p.fair, won) for _, p, _, _, won, _ in combos[:cut]])
    nights = args.days * (len(combos) - cut) / len(combos)
    print(f"{args.hours} ET, {len(ws)} windows, {len(combos)} combo plans; table from the first "
          f"{cut} (60%), tested on the last {len(combos) - cut} (~{nights:.0f} nights)")
    print("win table (fair from -> real win rate, n):", table)
    out = {"table": table, "results": []}
    for model in ("live", "old"):
        print(f"\nprices: {model}")
        print(f"{'rule':16} {'period':6} {'bets':>5} {'losses':>6} {'EV/bet':>8} {'total/$1':>9} {'$/night @$%.2f' % args.stake:>15}")
        for me in MIN_EDGES:
            for period, sel, n_nights in (("test", combos[cut:], nights), ("all", combos, args.days)):
                pnl, n, lost = 0.0, 0, 0
                for w, p, mk, paths, won, prices in sel:
                    price = prices[model]
                    if price > C.MAX_COMBO_COST:
                        continue
                    if me is not None:
                        edge = lookup(table, p.fair) / (price + fee_per_contract(price)) - 1
                        if edge < me:
                            continue
                    rn, rs, _, _ = E.bet(p, w, mk, paths, 0.5, 10, E.HAIRCUT, price=price)
                    pnl += rn + rs - 1; n += 1; lost += not won
                name = "no check (now)" if me is None else f"min edge {me * 100:.1f}%"
                ev = pnl / n if n else 0
                print(f"{name:16} {period:6} {n:5} {lost:6} {ev * 100:+7.2f}% {pnl:+9.2f} {pnl * args.stake / n_nights:+14.2f}")
                out["results"].append({"prices": model, "min_edge": me, "period": period, "bets": n,
                                       "losses": lost, "ev": ev, "total": pnl,
                                       "per_night": pnl * args.stake / n_nights})
    os.makedirs(os.path.join(os.path.dirname(__file__), "..", "out", "edge-study"), exist_ok=True)
    with open(os.path.join(os.path.dirname(__file__), "..", "out", "edge-study", "results.json"), "w") as f:
        json.dump(out, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
