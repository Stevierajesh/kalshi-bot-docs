"""
Compare the backtest's reconstruction with what the live bot actually saw.

Reads data/live/events.jsonl and data/live/snapshots.csv (copies of the cloud
bot's logs-live files) and, for every scheduled entry (minute :14 of a window)
that is also in the database, compares:
  - the legs picked (ticker + side), and their chance values
  - the rebuilt :14 quotes vs the real quotes the bot logged

  python -m bt.live_check
"""
import csv
import json
import os
import sys
from collections import defaultdict
from datetime import datetime

from . import db
from .strategy import load_windows, select_legs

LIVE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "live")


def _t(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _scheduled(iso):
    """True for scans the bot made at its scheduled :14/:29/:44/:59 entry."""
    t = _t(iso)
    return t.minute % 15 == 14 and t.second < 30


def compare(con, live_dir=LIVE_DIR):
    ev_path = os.path.join(live_dir, "events.jsonl")
    sn_path = os.path.join(live_dir, "snapshots.csv")
    if not os.path.exists(ev_path):
        return None
    scans = {}
    for line in open(ev_path):
        e = json.loads(line)
        if e.get("event") == "scan" and _scheduled(e["ts"]):
            scans[int(_t(e["window_close"]).timestamp())] = e
    snaps = defaultdict(dict)
    if os.path.exists(sn_path):
        for r in csv.DictReader(open(sn_path)):
            if _scheduled(r["logged_at"]):
                snaps[int(_t(r["window_close"]).timestamp())][r["ticker"]] = r
    if not scans:
        return {"windows": []}
    windows = {w.close_ts: w for w in load_windows(con, start=min(scans), end=max(scans))}
    rows, quote_diffs = [], []
    for close, e in sorted(scans.items()):
        w = windows.get(close)
        if w is None:
            rows.append({"close_ts": close, "status": "not in database"})
            continue
        live = {(l["market_ticker"], l["side"]): l["price"] for l in e.get("legs", [])}
        ours = {(l.market_ticker, l.side): l.price for l in select_legs(w)}
        both = set(live) & set(ours)
        rows.append({"close_ts": close, "status": "ok",
                     "live_legs": len(live), "backtest_legs": len(ours), "matched": len(both),
                     "only_live": sorted(f"{t} {s}" for t, s in set(live) - set(ours)),
                     "only_backtest": sorted(f"{t} {s}" for t, s in set(ours) - set(live)),
                     "max_price_diff": max((abs(live[k] - ours[k]) for k in both), default=0.0)})
        for m in w.markets:
            s = snaps.get(close, {}).get(m.ticker)
            if s and m.quote and s["yes_bid"] and s["yes_ask"]:
                quote_diffs.append((abs(float(s["yes_bid"]) - m.quote.bid),
                                    abs(float(s["yes_ask"]) - m.quote.ask)))
    n = len(quote_diffs)
    return {
        "windows": rows,
        "quotes_compared": n,
        "quotes_exact": sum(b < 1e-9 and a < 1e-9 for b, a in quote_diffs),
        "quotes_within_1c": sum(b <= 0.01 and a <= 0.01 for b, a in quote_diffs),
        "mean_abs_bid_diff": (sum(b for b, _ in quote_diffs) / n) if n else None,
        "mean_abs_ask_diff": (sum(a for _, a in quote_diffs) / n) if n else None,
    }


def main():
    res = compare(db.connect())
    if res is None:
        print(f"no live logs in {LIVE_DIR}")
        return 1
    for r in res["windows"]:
        when = datetime.fromtimestamp(r["close_ts"]).strftime("%b %d %H:%M")
        if r["status"] != "ok":
            print(f"{when}: {r['status']}")
            continue
        print(f"{when}: live {r['live_legs']} legs, backtest {r['backtest_legs']}, matched "
              f"{r['matched']}, max chance diff {r['max_price_diff']:.4f}"
              + (f"\n   only live: {r['only_live']}" if r["only_live"] else "")
              + (f"\n   only backtest: {r['only_backtest']}" if r["only_backtest"] else ""))
    if res["quotes_compared"]:
        print(f"\nquotes: {res['quotes_compared']} compared, {res['quotes_exact']} exact, "
              f"{res['quotes_within_1c']} within 1c; mean |bid diff| {res['mean_abs_bid_diff']:.4f}, "
              f"mean |ask diff| {res['mean_abs_ask_diff']:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
