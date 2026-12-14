"""
Cash-out rule study: no emergency sell vs. stricter confirmation.

The main backtest judges the cash-out from 1-minute candles, which can't tell
"2 readings in a row" from "10 in a row". This study replays the bot's monitor
second by second, using Kalshi's public trade prints for the final minute:

  1. Plan every window exactly as the bot does (bot.py's own functions), and
     price combos at fair + premium (accepted only up to MAX_COMBO_COST, 99c).
  2. Any leg whose exit-minute candle shows our side dipping below the highest
     threshold tested is a candidate: its trades for [close-60s, close] are
     downloaded (cached in data/kalshi.db, table exit_trades).
  3. The monitor is replayed: one check per second from entry + MONITOR_START
     to close - 2s. A leg's value at a check is the last trade price at or
     before it (our side). A leg with no trades keeps its entry price. A leg
     that never dips below the threshold in the candle never triggers.
  4. On a trigger, the combo is sold at the product of every leg's value
     SALE_DELAY seconds later (the maker's confirmation time), minus a haircut,
     minus Kalshi's fee. Settlement uses the real market results.

  python -m bt.exit_study --days 70 --hours 21-8      # the bot's nightly hours
  python -m bt.exit_study --days 70                    # all hours

Read-only, public data, no API key. Never touches ../kalshi-bot or the cloud.
"""
import argparse
import json
import math
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import db
from .api import Api
from .botlink import C
from .execution import fee_per_contract
from .portfolio import Sizing, run
from .snapshot import side_range
from .strategy import collections_from_db, load_windows, market_index, plan_window

MONITOR_START = 8      # s after entry: live fills take ~7.4 s, then watching starts
STOP_BEFORE = 2        # MONITOR_STOP_BEFORE_CLOSE
SALE_DELAY = 3         # s from trigger to the maker's fill (live: 3-4 s)
PREMIUM = 0.0135       # combo price over fair (live median Dec 12-13: ~1.1c)
HAIRCUT = 0.02         # sale price below the combo's value at fill time
MIXED = -9.0           # sale-price scenario flag, see bet()
START = 22.60
TIERS = ((45.20, 0.5),)

VARIANTS = [  # (label, EXIT_BELOW, EXIT_CONFIRM_CHECKS)
    ("No emergency sell", 0.0, 0),
    ("80%, 2 checks (live now)", 0.80, 2),
    ("80%, 5 checks", 0.80, 5),
    ("80%, 10 checks", 0.80, 10),
    ("80%, 15 checks", 0.80, 15),
    ("80%, 20 checks", 0.80, 20),
    ("90%, 2 checks (old)", 0.90, 2),
    ("50%, 2 checks", 0.50, 2),
]
CANDIDATE_BELOW = max(v[1] for v in VARIANTS)

TRADES_SCHEMA = """
CREATE TABLE IF NOT EXISTS exit_trades (
    ticker TEXT NOT NULL, ts REAL NOT NULL, yes_price REAL NOT NULL, count REAL
);
CREATE INDEX IF NOT EXISTS exit_trades_t ON exit_trades(ticker, ts);
CREATE TABLE IF NOT EXISTS exit_trades_fetched (ticker TEXT PRIMARY KEY, n INTEGER);
"""


def _ts(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def fetch_trades(api, con, ticker, close_ts):
    """Trades of one market in its final minute, cached."""
    if con.execute("SELECT 1 FROM exit_trades_fetched WHERE ticker=?", (ticker,)).fetchone() is None:
        params = {"ticker": ticker, "min_ts": close_ts - 75, "max_ts": close_ts + 5, "limit": 1000}
        rows = list(api.paginate("/markets/trades", "trades", params))
        if not rows:  # settled before Kalshi's archive cutoff
            rows = list(api.paginate("/historical/trades", "trades", params))
        con.executemany("INSERT INTO exit_trades VALUES (?,?,?,?)",
                        [(ticker, _ts(t["created_time"]), float(t["yes_price_dollars"]),
                          float(t.get("count_fp") or 0)) for t in rows])
        con.execute("INSERT OR REPLACE INTO exit_trades_fetched VALUES (?,?)", (ticker, len(rows)))
        con.commit()
    return [(r[0], r[1]) for r in con.execute(
        "SELECT ts, yes_price FROM exit_trades WHERE ticker=? AND ts BETWEEN ? AND ? ORDER BY ts",
        (ticker, close_ts - 75, close_ts))]


class Path:
    """Our side's last-trade value of one leg, second by second."""

    def __init__(self, trades, side, entry_value):
        self.ts = [t for t, _ in trades]
        self.v = [(p if side == "yes" else 1 - p) for _, p in trades]
        self.entry_value = entry_value

    def at(self, t):
        lo, hi = 0, len(self.ts)
        while lo < hi:
            mid = (lo + hi) // 2
            if self.ts[mid] <= t:
                lo = mid + 1
            else:
                hi = mid
        return self.v[lo - 1] if lo else self.entry_value


def dips_in_candle(m, side, below):
    r = side_range(m.exit, side)
    return r is None or r[0] < below   # our side's bid low (<= its mid) went under


def replay(paths, entry_ts, close_ts, below, checks):
    """First second at which some leg has been below `below` for `checks` checks in a row."""
    if below <= 0:
        return None
    run_len = defaultdict(int)
    t = entry_ts + MONITOR_START
    while t < close_ts - STOP_BEFORE:
        for tk, p in paths.items():
            if p is None:
                continue
            if p.at(t) < below:
                run_len[tk] += 1
                if run_len[tk] >= checks:
                    return t, tk, p.at(t)
            else:
                run_len[tk] = 0
        t += 1
    return None


def bet(plan, w, mk, paths, below, checks, haircut, price=None):
    """Per $1 staked: (r_now, r_settle, won, info). `price` overrides fair + PREMIUM."""
    won = all(mk[l.market_ticker].result == l.side for l in plan.legs)
    if price is None:
        price = round(plan.fair + PREMIUM, 3) if plan.kind == "COMBO" else plan.legs[0].ask
    contracts = 1 / (price + fee_per_contract(price))
    trig = replay(paths, w.entry_ts, w.close_ts, below, checks)
    if trig is None:
        return 0.0, contracts * won, won, None
    t, tk, v = trig
    t_fill = t + (SALE_DELAY if plan.kind == "COMBO" else 1)
    value = 1.0
    for l in plan.legs:
        p = paths.get(l.market_ticker)
        value *= p.at(t_fill) if p is not None else l.price
    # haircut < 0 means a fixed sale price of -haircut (e.g. -0.75: what live got);
    # MIXED: a combo that would have won sells at 75c (both live false alarms did),
    # one that is really losing sells at its market value - HAIRCUT.
    if haircut == MIXED:
        sale = 0.75 if won else max(0.01, value - HAIRCUT)
    else:
        sale = -haircut if haircut < 0 else max(0.01, value - haircut)
    return contracts * (sale - fee_per_contract(sale)), 0.0, won, \
        {"t": t, "leg": tk, "read": v, "sale": sale, "won": won}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=float, default=70)
    ap.add_argument("--hours", default=None, help="only bet in these ET entry hours, e.g. 21-8")
    ap.add_argument("--db", default=db.DEFAULT_PATH)
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "out", "exit-study"))
    args = ap.parse_args(argv)

    con = db.connect(args.db)
    con.executescript(TRADES_SCHEMA)
    fetched = {r[0] for r in con.execute("SELECT close_ts FROM windows_fetched")}
    end = max(fetched)
    windows = [w for w in load_windows(con, start=end - int(args.days * 86400), end=end)
               if w.markets and w.close_ts in fetched
               and sum(m.quote is not None for m in w.markets) >= 0.9 * len(w.markets)]
    label = "all hours"
    if args.hours:
        a, b = (int(x) for x in args.hours.split("-"))
        tz = ZoneInfo("America/New_York")
        def ok(w):
            h = datetime.fromtimestamp(w.entry_ts, tz).hour
            return (a <= h < b) if a < b else (h >= a or h < b)
        windows = [w for w in windows if ok(w)]
        label = f"entries {a}:00-{b}:00 ET"
    colls = collections_from_db(con)
    api = Api()

    # plans, accepted prices, and the trade paths of legs that dipped
    bets = []
    for w in windows:
        p = plan_window(w, colls)
        if p.kind not in ("COMBO", "SINGLE"):
            continue
        mk = market_index(w)
        if any(mk[l.market_ticker].result not in ("yes", "no") for l in p.legs):
            continue  # voided leg: refunded either way
        if p.kind == "COMBO":
            if round(p.fair + PREMIUM, 3) > C.MAX_COMBO_COST:
                continue  # no acceptable quote (the 99c ceiling)
        elif p.legs[0].ask is None:
            continue
        paths = {}
        for l in p.legs:
            m = mk[l.market_ticker]
            if dips_in_candle(m, l.side, CANDIDATE_BELOW):
                paths[l.market_ticker] = Path(fetch_trades(api, con, m.ticker, w.close_ts), l.side, l.price)
            else:
                paths[l.market_ticker] = None
        bets.append((w, p, mk, paths))
    print(f"{label}: {len(windows)} windows, {len(bets)} bets, "
          f"{sum(v is not None for *_, ps in bets for v in ps.values())} legs replayed "
          f"({api.calls} trade requests)", flush=True)

    first, last = windows[0].close_ts, windows[-1].close_ts
    half = first + (last - first) / 2
    results = []
    for name, below, checks in VARIANTS:
        for haircut in (HAIRCUT, 0.0, 0.05, -0.75, MIXED):
            outs, rows = {}, []
            from .execution import Outcome
            for w, p, mk, paths in bets:
                r_now, r_set, won, info = bet(p, w, mk, paths, below, checks, haircut)
                outs[w.close_ts] = Outcome(True, "ok", p.kind, None, math.inf, r_now, r_set, won,
                                           False, info is not None, "", 1.0 if info else 0.0)
                rows.append((w.close_ts, r_now + r_set - 1, won, info, r_set_if_held(p, won)))
            res = summarize(rows, half)
            with_c = {k: v for k, v in outs.items()}
            for sizing_name, sizing in (("tiered", Sizing("tiered", tiers=TIERS)),):
                pr = run(windows, with_c, sizing, START, 5)
                res["compound"] = {"final": pr.final_total, "peak": pr.peak, "max_drawdown": pr.max_drawdown,
                                   "bets": pr.bets, "ruined": pr.ruined_at is not None}
            res.update(name=name, below=below, checks=checks, haircut=haircut)
            if below > 0 and haircut == HAIRCUT:
                res["breakeven_sale"] = breakeven(bets, below, checks)
            if haircut == HAIRCUT:
                res["events"] = [dict(ts=t, **i, legs=None) for t, _, _, i, _ in rows if i]
            results.append(res)

    os.makedirs(args.out, exist_ok=True)
    tag = (args.hours or "all").replace("-", "_")
    path = os.path.join(args.out, f"results_{tag}.json")
    meta = {"label": label, "days": args.days, "first": first, "last": last, "windows": len(windows),
            "bets": len(bets), "premium": PREMIUM, "haircut": HAIRCUT, "sale_delay": SALE_DELAY,
            "start": START, "tiers": TIERS}
    with open(path, "w") as f:
        json.dump({"meta": meta, "results": results}, f, indent=1, default=str)
    print_table(meta, results)
    print("->", os.path.abspath(path))
    return 0


def breakeven(bets, below, checks):
    """Fixed sale price at which this rule's total equals never selling."""
    held = sum(r_set_if_held(p, all(mk[l.market_ticker].result == l.side for l in p.legs))
               for _, p, mk, _ in bets)
    def total(s):
        return sum(bet(p, w, mk, ps, below, checks, -s)[0] + bet(p, w, mk, ps, below, checks, -s)[1] - 1
                   for w, p, mk, ps in bets)
    lo, hi = 0.01, 0.99
    if total(hi) < held:
        return None
    for _ in range(30):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if total(mid) < held else (lo, mid)
    return round(hi, 3)


def r_set_if_held(p, won):
    price = round(p.fair + PREMIUM, 3) if p.kind == "COMBO" else p.legs[0].ask
    return 1 / (price + fee_per_contract(price)) * won - 1


def summarize(rows, half):
    n = len(rows)
    pnl = [r[1] for r in rows]
    cash = [r for r in rows if r[3]]
    false_alarm = [r for r in cash if r[2]]
    saved = [r for r in cash if not r[2]]
    losses_held = [r for r in rows if not r[2] and not r[3]]
    halves = {}
    for k, sel in (("first_half", [r for r in rows if r[0] < half]),
                   ("second_half", [r for r in rows if r[0] >= half])):
        halves[k] = {"bets": len(sel), "ev": sum(r[1] for r in sel) / len(sel) if sel else None,
                     "total": sum(r[1] for r in sel)}
    return {
        "bets": n, "settled_wins": sum(r[2] for r in rows),
        "ev_per_dollar": sum(pnl) / n, "total_per_dollar": sum(pnl),
        "cashouts": len(cash), "false_alarms": len(false_alarm), "saved_losers": len(saved),
        # vs. holding the same bet to settlement, per $1 staked
        "false_alarm_cost": sum(r[1] - r[4] for r in false_alarm),
        "saved_amount": sum(r[1] - r[4] for r in saved),
        "losses_held": len(losses_held), "worst": min(pnl), **halves,
    }


def print_table(meta, results):
    print(f"\n{meta['label']}, {meta['bets']} bets, premium {meta['premium'] * 100:.2f}c")
    print(f"{'variant':28} {'hc':>4} {'cash':>5} {'false':>5} {'saved':>5} {'lost':>4} "
          f"{'EV/bet':>8} {'total/$1':>9} {'1st half':>8} {'2nd half':>8} {'b/even':>6}")
    for r in results:
        hc = "mix" if r['haircut'] == MIXED else f"@{-r['haircut'] * 100:.0f}" if r['haircut'] < 0 \
            else f"{r['haircut'] * 100:3.0f}c"
        be = r.get("breakeven_sale")
        print(f"{r['name']:28} {hc:>4} {r['cashouts']:5d} {r['false_alarms']:5d} "
              f"{r['saved_losers']:5d} {r['losses_held']:4d} {r['ev_per_dollar'] * 100:+7.2f}% "
              f"{r['total_per_dollar']:+9.2f} {r['first_half']['ev'] * 100:+7.2f}% "
              f"{r['second_half']['ev'] * 100:+7.2f}% {('%.0fc' % (be * 100)) if be else '':>6}")


if __name__ == "__main__":
    sys.exit(main())
