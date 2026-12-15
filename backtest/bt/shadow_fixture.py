"""Replay historical windows through the shadow framework (fixture data, NOT prospective).

Builds shadow snapshots from data/kalshi.db (entry quotes, the minute-before-entry candle as
the watch low) and data/spot.db (Coinbase candles), runs every registered experiment, settles
from the stored market results, extends the virtual portfolios and writes a sample report.
Every record is tagged source="historical-fixture" and the report says so: this checks the
pipeline and the feature definitions; it is not evidence about future performance.

Cross-checks against the historical studies:
  - the shadow control's legs vs bt/studies.py rule C on the same window;
  - the shadow strike-distance z vs the studies' z for the same leg.

    KALSHI_BOT_DIR=../kalshi-bot-shadow python -m bt.shadow_fixture --days 7 --out out/shadow-fixture
"""
import argparse
import math
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone

from .botlink import KALSHI_BOT_DIR, C  # noqa: F401  (puts the bot on the import path)
from . import db
from . import loss_study as L
from . import studies as S
from .strategy import collections_from_db

sys.path.insert(0, KALSHI_BOT_DIR)
from shadow import observer, pricing, report, store, strategies, worker  # noqa: E402

SOURCE = "historical-fixture"


def build_snaps(con, days):
    windows, pre = L.load(con)
    colls = collections_from_db(con)
    last = max(w.close_ts for w in windows) // 86400
    windows = [w for w in windows if w.close_ts // 86400 > last - days]
    spot = sqlite3.connect("data/spot.db")
    order = {s: i for i, s in enumerate(C.SERIES)}
    out = []
    for w in windows:
        entry = w.close_ts - 60
        ms = sorted(w.markets, key=lambda m: (order.get(m.series, 99), m.ticker))
        markets, lows = [], {}
        strikes = {r["ticker"]: r["floor_strike"] for r in con.execute(
            "SELECT ticker, floor_strike FROM markets WHERE close_ts=?", (w.close_ts,))}
        for m in ms:
            q = m.quote
            markets.append([m.series, {
                "ticker": m.ticker, "event_ticker": m.event, "status": "active",
                "close_time": datetime.fromtimestamp(w.close_ts, timezone.utc).isoformat(),
                "exchange_index": 0, "floor_strike": strikes.get(m.ticker), "strike_type": "greater_or_equal",
                "yes_bid_dollars": f"{q.bid:.4f}", "yes_ask_dollars": f"{q.ask:.4f}",
                "no_bid_dollars": f"{1 - q.ask:.4f}", "no_ask_dollars": f"{1 - q.bid:.4f}"}])
            for c in pre.get(m.ticker, []):
                if c["end_ts"] == entry:
                    for side in ("yes", "no"):
                        v = L.side_mid_low(c, side)
                        if v is not None:
                            lows[f"{m.ticker}|{side}"] = v
        spot_block = {}
        for product in sorted(set(observer.features.PRODUCTS.values())):
            rows = spot.execute("SELECT ts, low, high, open, close, volume FROM spot WHERE product=? AND ts>=? AND ts<? "
                                "ORDER BY ts", (product, entry - 70 * 60, entry)).fetchall()
            spot_block[product] = {"candles": [list(r) for r in rows]}
        coll = [{"collection_ticker": c["collection_ticker"], "size_min": c["size_min"], "size_max": c["size_max"],
                 "associated_events": [{"ticker": m.event, "is_yes_only": c["series"][m.series]}
                                       for m in ms if m.series in c["series"]]} for c in colls]
        out.append({"window_id": observer.window_id(w.close_ts), "close_ts": w.close_ts,
                    "window_close": datetime.fromtimestamp(w.close_ts, timezone.utc).isoformat(),
                    "decision_ts": datetime.fromtimestamp(entry, timezone.utc).isoformat(), "decision_unix": entry,
                    "source": SOURCE, "late": False, "markets": markets,
                    "watch": {"lows": lows, "reads": 1, "note": "minute-before-entry candle mid-low (fixture)"},
                    "select_price_basis": "mid", "spot": spot_block, "collections": coll,
                    "collections_fetched_at": "historical", "prod_commit": None})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--out", default="out/shadow-fixture")
    a = ap.parse_args(argv)
    shutil.rmtree(a.out, ignore_errors=True)
    os.makedirs(a.out)
    con = db.connect()
    snaps = build_snaps(con, a.days)
    reg = strategies.load_registry()
    sc = store.connect(os.path.join(a.out, "shadow.db"))
    for s in snaps:
        worker.record_window(sc, s, reg, now="historical-fixture")
    # settlement results from the database (no network)
    import json
    tickers = {l["ticker"] for (pj,) in sc.execute("SELECT payload_json FROM decisions")
               for l in json.loads(pj)["legs"]}
    for t in tickers:
        r = con.execute("SELECT result FROM markets WHERE ticker=?", (t,)).fetchone()
        if r and r["result"] in ("yes", "no"):
            store.insert(sc, "leg_results", {"ticker": t, "result": r["result"], "fetched_at": "historical"}, commit=False)
    sc.commit()
    far = 4e9
    worker.record_executions(sc, reg, pricing.Model(), now_unix=far)
    worker.settle(sc, now_unix=far)
    worker.extend_portfolios(sc, reg)

    # cross-checks against the historical studies
    recs, _ = S.build(con, S.Spot())
    byts = {r["close_ts"]: r for r in recs}
    agree = total = 0
    zdiff = []
    for s in snaps:
        d = sc.execute("SELECT payload_json FROM decisions WHERE window_id=? AND experiment_id='control-98'",
                       (s["window_id"],)).fetchone()
        r = byts.get(s["close_ts"])
        if not d or not r:
            continue
        import json
        d = json.loads(d[0])
        mine = sorted((l["ticker"], l["side"]) for l in d["legs"]) if d["kind"] == "COMBO" else []
        theirs = sorted((l["ticker"], l["side"]) for l in S.RULES["live"](r["legs"]))
        theirs = theirs if len(theirs) >= 2 else []
        total += 1
        agree += mine == theirs
        zs = {l["ticker"]: l["z"] for l in r["legs"]}
        for l in d["legs"]:
            if l["z"] is not None and zs.get(l["ticker"]) is not None:
                zdiff.append(abs(l["z"] - zs[l["ticker"]]))
    checks = {"windows": len(snaps), "control_vs_study_rule_c_same_legs": f"{agree}/{total}",
              "z_compared": len(zdiff), "z_max_abs_diff": max(zdiff) if zdiff else None}
    r = report.build(sc, reg, "all")
    md = ("> **HISTORICAL FIXTURE, not prospective evidence.** Generated from the backtest database "
          f"({a.days} days to Dec 13) to test the pipeline. Watch lows come from 1-minute candles; "
          "prices are the frozen model's estimates (there are no production quotes in this data).\n\n"
          f"Cross-checks: control vs study rule C, same legs in {checks['control_vs_study_rule_c_same_legs']} "
          f"windows; strike-distance z vs the study's, max difference {checks['z_max_abs_diff']} over "
          f"{checks['z_compared']} legs.\n\n" + report.markdown(r))
    import json
    json.dump({"checks": checks, "report": r}, open(os.path.join(a.out, "report.json"), "w"), indent=1, default=str)
    open(os.path.join(a.out, "sample-report.md"), "w").write(md)
    print(json.dumps(checks, indent=1))
    print(md)


if __name__ == "__main__":
    main()
