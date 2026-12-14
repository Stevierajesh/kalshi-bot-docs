"""
What actually causes losses? Leg-level study of the bot's picks.

For every window, legs are chosen exactly as the bot does (bot.pick_leg via
strategy.select_legs; combos via strategy.plan_window). For each chosen leg we
measure only what was knowable at entry (:14:00), from the 1-minute candles of
the 5 minutes BEFORE entry, plus the leg's real result:

  p        entry chance (bot's own number)
  low1     lowest mid of our side in the minute before entry (:13 -> :14)
  low5     lowest mid of our side in the 5 minutes before entry
  bidlow1  lowest BID of our side in the minute before entry (noisier: empty books)
  vol1     contracts traded in the minute before entry
  spread   ask - bid of our side at entry
  category crypto / metal / energy / fx;  hour (ET), weekday

Then: leg failure rates by each feature, how much of all losses each feature
explains, and combo-level rules (drop shaky legs / skip shaky windows / cap legs)
picked on the first 60% of days and checked on the last 40%.

  python -m bt.loss_study --out out/loss_study

Read-only, public data already in data/kalshi.db. Never touches ../kalshi-bot.
"""
import argparse
import json
import os
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import db
from .botlink import C, bot
from .execution import fee_per_contract
from .snapshot import ENTRY_OFFSET, entry_quote
from .strategy import Mkt, Window, collections_from_db, plan_window

ET = ZoneInfo("America/New_York")
CATEGORY = {
    "KXBTC15M": "crypto", "KXETH15M": "crypto", "KXSOL15M": "crypto", "KXXRP15M": "crypto",
    "KXDOGE15M": "crypto", "KXBNB15M": "crypto", "KXHYPE15M": "crypto", "KXNEAR15M": "crypto",
    "KXZEC15M": "crypto", "KXGOLD15M": "metal", "KXSILVER15M": "metal", "KXPLATINUM15M": "metal",
    "KXPALLADIUM15M": "metal", "KXCOPPER15M": "metal", "KXWTI15M": "energy", "KXNATGAS15M": "energy",
    "KXEURUSD15M": "fx", "KXGBPUSD15M": "fx", "KXUSDJPY15M": "fx", "KXUSDCAD15M": "fx",
    "KXAUDUSD15M": "fx",
}


def side_mid_low(c, side):
    """Lowest mid of our side during candle c (None if the book was empty)."""
    bl, bh, al, ah = c["bid_low"], c["bid_high"], c["ask_low"], c["ask_high"]
    if side == "yes":
        if bl is None or al is None:
            return None
        return (bl + al) / 2
    if bh is None or ah is None:
        return None
    return 1 - (bh + ah) / 2


def side_bid_low(c, side):
    if side == "yes":
        return c["bid_low"] if c["bid_low"] is not None else 0.0
    return 1 - c["ask_high"] if c["ask_high"] is not None else 0.0


def load(con):
    """Windows with entry quotes plus, per market, the pre-entry candles."""
    mk, pre = {}, {}
    for r in con.execute("SELECT * FROM markets"):
        if r["series"] in C.SERIES:
            mk[r["ticker"]] = Mkt(r["ticker"], r["series"], r["event_ticker"], r["close_ts"], r["result"] or "")
    cur, cs = None, []

    def finish(t, cs):
        m = mk.get(t)
        if m is None:
            return
        entry = m.close_ts - ENTRY_OFFSET
        m.quote = entry_quote(cs, entry)
        before = [c for c in cs if c["end_ts"] <= entry]
        m.entry_volume = before[-1]["volume"] if before else None
        pre[t] = [dict(c) for c in before[-5:]]  # the 5 minutes before entry

    for c in con.execute("SELECT * FROM candles ORDER BY ticker, end_ts"):
        if c["ticker"] != cur:
            if cur is not None:
                finish(cur, cs)
            cur, cs = c["ticker"], []
        cs.append(c)
    if cur is not None:
        finish(cur, cs)
    windows = {}
    for m in mk.values():
        if m.quote is None:
            continue
        windows.setdefault(m.close_ts, Window(m.close_ts)).markets.append(m)
    return [windows[k] for k in sorted(windows)], pre


def leg_features(leg, m, cs):
    entry = m.close_ts - ENTRY_OFFSET
    last = [c for c in cs if c["end_ts"] == entry]
    lows = [side_mid_low(c, leg.side) for c in cs]
    lows = [x for x in lows if x is not None]
    l1 = [side_mid_low(c, leg.side) for c in last]
    l1 = [x for x in l1 if x is not None]
    q = m.quote
    s_bid, s_ask = (q.bid, q.ask) if leg.side == "yes" else (1 - q.ask, 1 - q.bid)
    t = datetime.fromtimestamp(m.close_ts, timezone.utc).astimezone(ET)
    return {
        "ticker": m.ticker, "series": m.series, "category": CATEGORY.get(m.series, "other"),
        "close_ts": m.close_ts, "side": leg.side, "p": round(leg.price, 4),
        "low1": round(min(l1), 4) if l1 else None,
        "low5": round(min(lows), 4) if lows else None,
        "bidlow1": round(side_bid_low(last[0], leg.side), 4) if last else None,
        "vol1": m.entry_volume, "spread": round(s_ask - s_bid, 4),
        "hour": t.hour, "weekday": t.weekday(), "won": m.result == leg.side,
    }


def rate(rows):
    n = len(rows)
    lost = sum(1 for r in rows if not r["won"])
    return n, lost, (lost / n if n else 0.0)


def table(rows, key, bins):
    """Failure rate per bin. bins: list of (label, predicate)."""
    out = []
    total_lost = sum(1 for r in rows if not r["won"])
    for label, pred in bins:
        sel = [r for r in rows if pred(r)]
        n, lost, fr = rate(sel)
        out.append({"bin": label, "legs": n, "lost": lost, "fail_rate": fr,
                    "share_of_legs": n / len(rows) if rows else 0,
                    "share_of_losses": lost / total_lost if total_lost else 0})
    return {"feature": key, "rows": out}


def lowbins(key):
    def b(lo, hi):
        return lambda r: r[key] is not None and lo <= r[key] < hi
    return [("< 50%", b(0, .5)), ("50-80%", b(.5, .8)), ("80-90%", b(.8, .9)),
            ("90-95%", b(.9, .95)), ("95-98%", b(.95, .98)), (">= 98%", b(.98, 1.01)),
            ("no data", lambda r: r[key] is None)]


# --- combo-level rules --------------------------------------------------------
PREMIUM = 0.0135   # central backtest assumption: paid fair + 1.35c (live median ~1c weekend, ~5c weekday)


def combo_ev(fair, won, premium=PREMIUM):
    price = min(C.MAX_COMBO_COST, fair + premium)
    if fair + premium > C.MAX_COMBO_COST + 1e-9:
        return None  # no acceptable quote: no bet
    cost = price + fee_per_contract(price)
    return (1.0 if won else 0.0) / cost - 1


def simulate(combos, rule, premium=PREMIUM):
    """combos: list of (window close, [leg feature dicts]). rule(legs) -> legs to keep or None (skip)."""
    bets, wins, ev, legs_n = 0, 0, 0.0, 0
    for _, legs in combos:
        keep = rule(legs)
        if not keep or len(keep) < 2:
            continue
        fair = 1.0
        for l in keep:
            fair *= l["p"]
        won = all(l["won"] for l in keep)
        r = combo_ev(fair, won, premium)
        if r is None:
            continue
        bets += 1
        wins += won
        ev += r
        legs_n += len(keep)
    return {"bets": bets, "losses": bets - wins, "win_rate": wins / bets if bets else 0,
            "avg_legs": legs_n / bets if bets else 0, "ev_per_bet": ev / bets if bets else 0,
            "bets_per_loss": bets / (bets - wins) if bets > wins else None}


def rules():
    base = {"bot as is": lambda legs: legs}
    for th in (0.5, 0.8, 0.9, 0.95):
        base[f"drop legs with low1 < {th:.0%}"] = (lambda th: lambda legs: [l for l in legs if l["low1"] is None or l["low1"] >= th])(th)
        base[f"drop legs with low5 < {th:.0%}"] = (lambda th: lambda legs: [l for l in legs if l["low5"] is None or l["low5"] >= th])(th)
        base[f"skip window if any low5 < {th:.0%}"] = (lambda th: lambda legs: None if any(l["low5"] is not None and l["low5"] < th for l in legs) else legs)(th)
    for k in (4, 6, 8):
        base[f"max {k} legs (highest chance)"] = (lambda k: lambda legs: sorted(legs, key=lambda l: -l["p"])[:k])(k)
    base["drop legs with low1 < 98%"] = lambda legs: [l for l in legs if l["low1"] is None or l["low1"] >= .98]
    for mp in (0.99, 0.995):
        base[f"MIN_PROB {mp}"] = (lambda mp: lambda legs: [l for l in legs if l["p"] >= mp])(mp)
    base["MIN_PROB 0.99 + drop low1 < 90%"] = lambda legs: [l for l in legs if l["p"] >= .99 and (l["low1"] is None or l["low1"] >= .9)]
    base["MIN_PROB 0.99 + drop low1 < 95%"] = lambda legs: [l for l in legs if l["p"] >= .99 and (l["low1"] is None or l["low1"] >= .95)]
    base["max 9 legs (highest chance)"] = lambda legs: sorted(legs, key=lambda l: -l["p"])[:9]
    base["crypto legs only"] = lambda legs: [l for l in legs if l["category"] == "crypto"]
    base["drop low5 < 90% + max 6 legs"] = lambda legs: sorted([l for l in legs if l["low5"] is None or l["low5"] >= .9], key=lambda l: -l["p"])[:6]
    return base


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/loss_study")
    ap.add_argument("--hours", default=None, help="e.g. 21-8 = only windows closing 9 PM-8 AM ET")
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    con = db.connect()
    colls = collections_from_db(con)
    windows, pre = load(con)
    if a.hours:
        h0, h1 = (int(x) for x in a.hours.split("-"))
        def keep(w):
            h = datetime.fromtimestamp(w.close_ts, timezone.utc).astimezone(ET).hour
            return h >= h0 or h < h1 if h0 > h1 else h0 <= h < h1
        windows = [w for w in windows if keep(w)]

    legs_all, combos = [], []
    for w in windows:
        plan = plan_window(w, colls)
        if plan.kind != "COMBO":
            continue
        idx = {m.ticker: m for m in w.markets}
        feats = []
        for leg in plan.legs:
            m = idx[leg.market_ticker]
            if m.result not in ("yes", "no"):
                feats = None
                break
            feats.append(leg_features(leg, m, pre.get(m.ticker, [])))
        if feats:
            combos.append((w.close_ts, feats))
            legs_all.extend(feats)

    days = sorted({c // 86400 for c, _ in combos})
    cut = days[int(len(days) * 0.6)] * 86400 if days else 0
    first = [c for c in combos if c[0] < cut]
    last = [c for c in combos if c[0] >= cut]

    res = {"windows": len(windows), "combos": len(combos), "legs": len(legs_all),
           "days": len(days), "split_day": datetime.fromtimestamp(cut, timezone.utc).date().isoformat(),
           "leg_fail_rate": rate(legs_all)[2], "combo_loss_rate": sum(1 for _, l in combos if not all(x["won"] for x in l)) / max(1, len(combos))}
    res["tables"] = [
        table(legs_all, "low1 (lowest mid, minute before entry)", lowbins("low1")),
        table(legs_all, "low5 (lowest mid, 5 minutes before entry)", lowbins("low5")),
        table(legs_all, "bidlow1 (lowest bid, minute before entry)", lowbins("bidlow1")),
        table(legs_all, "p (entry chance)", [(f"{lo:.3f}-{hi:.3f}", (lambda lo, hi: lambda r: lo <= r["p"] < hi)(lo, hi))
                                             for lo, hi in ((.98, .985), (.985, .99), (.99, .995), (.995, .999), (.999, 1.01))]),
        table(legs_all, "category", [(k, (lambda k: lambda r: r["category"] == k)(k)) for k in ("crypto", "metal", "energy", "fx")]),
        table(legs_all, "series", [(k, (lambda k: lambda r: r["series"] == k)(k)) for k in sorted({r["series"] for r in legs_all})]),
        table(legs_all, "volume in minute before entry", [("0", lambda r: not r["vol1"]), ("1-100", lambda r: r["vol1"] and r["vol1"] <= 100),
                                                          ("100-1000", lambda r: r["vol1"] and 100 < r["vol1"] <= 1000), ("> 1000", lambda r: r["vol1"] and r["vol1"] > 1000)]),
        table(legs_all, "spread at entry", [("<= 1c", lambda r: r["spread"] <= .011), ("1-3c", lambda r: .011 < r["spread"] <= .031),
                                            ("3-10c", lambda r: .031 < r["spread"] <= .1), ("> 10c", lambda r: r["spread"] > .1)]),
        table(legs_all, "hour ET (window close)", [(f"{h:02d}", (lambda h: lambda r: r["hour"] == h)(h)) for h in range(24)]),
        table(legs_all, "weekday", [(d, (lambda i: lambda r: r["weekday"] == i)(i)) for i, d in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"))]),
    ]
    # combos by number of legs
    by_n = defaultdict(list)
    for c, l in combos:
        by_n[min(len(l), 16)].append(all(x["won"] for x in l))
    res["combo_by_legs"] = [{"legs": k if k < 16 else "16+", "combos": len(v), "lost": v.count(False),
                             "loss_rate": v.count(False) / len(v)} for k, v in sorted(by_n.items())]
    # the losing legs themselves
    res["losing_legs"] = [l for l in legs_all if not l["won"]]
    # rules: chosen on first 60%, checked on last 40%
    res["rules"] = []
    for name, rule in rules().items():
        res["rules"].append({"rule": name, "first60": simulate(first, rule), "last40": simulate(last, rule),
                             "all": simulate(combos, rule), "all_5c": simulate(combos, rule, 0.05)})
    with open(os.path.join(a.out, "results.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    print_report(res)


def pct(x, d=2):
    return f"{x * 100:.{d}f}%"


def print_report(res):
    print(f"{res['days']} days, {res['windows']} windows, {res['combos']} combos, {res['legs']} legs "
          f"(split at {res['split_day']})")
    print(f"leg fail rate {pct(res['leg_fail_rate'], 3)}, combo loss rate {pct(res['combo_loss_rate'])}\n")
    for t in res["tables"]:
        print(t["feature"])
        print(f"  {'bin':<14}{'legs':>8}{'lost':>6}{'fail':>9}{'%legs':>8}{'%losses':>9}")
        for r in t["rows"]:
            if r["legs"]:
                print(f"  {r['bin']:<14}{r['legs']:>8}{r['lost']:>6}{pct(r['fail_rate']):>9}"
                      f"{pct(r['share_of_legs'], 1):>8}{pct(r['share_of_losses'], 1):>9}")
        print()
    print("combos by number of legs")
    for r in res["combo_by_legs"]:
        print(f"  {str(r['legs']):>4} legs: {r['combos']:>5} combos, {r['lost']:>4} lost ({pct(r['loss_rate'])})")
    print("\nrules (EV per bet at fair + 1.35c; 'EV @5c' at fair + 5c; '1 loss/' = bets per loss)")
    print(f"  {'rule':<36}{'bets':>6}{'loss':>6}{'1 loss/':>8}{'1st60':>7}{'last40':>7}{'legs':>6}{'EV 1st60':>10}{'EV last40':>10}{'EV all':>9}{'EV @5c':>9}")
    for r in res["rules"]:
        a = r["all"]
        f = lambda x: f"{x:.0f}" if x else "none"
        print(f"  {r['rule']:<36}{a['bets']:>6}{a['losses']:>6}{f(a['bets_per_loss']):>8}{f(r['first60']['bets_per_loss']):>7}{f(r['last40']['bets_per_loss']):>7}{a['avg_legs']:>6.1f}"
              f"{pct(r['first60']['ev_per_bet']):>10}{pct(r['last40']['ev_per_bet']):>10}{pct(a['ev_per_bet']):>9}{pct(r['all_5c']['ev_per_bet']):>9}")
    lost = res["losing_legs"]
    if lost:
        warn = lambda l: l["p"] < .99 or (l["low1"] is not None and l["low1"] < .9)
        print(f"\nlosing legs: {len(lost)}; with a warning sign (entry < 99% or dipped below 90% in the minute before): "
              f"{sum(map(warn, lost))} ({pct(sum(map(warn, lost)) / len(lost), 0)})")


if __name__ == "__main__":
    main()
