"""Look-ahead audit of the historical data and the studies (Dec 14).

Tests that the 1-minute candles are labelled by the END of their minute (so the candle the
backtest reads at entry, end_ts = close - 60, holds nothing from after entry):

  A. volume: Kalshi's public trade prints for the final 75 s of 1,805 markets are compared with
     the candles. If end-labelled, the candle ending at close holds the trades of the final
     minute and the entry candle holds none of them.
  B. price: the entry candle's traded range vs trades made after entry.
  C. live: the bot's own logged chance at :14:00 vs the historical entry candle and vs the
     candle one minute later.
  D. code: every candle each leg feature reads is re-derived and checked against entry time.
  E. spot: the Coinbase candle used at entry starts 60 s before entry (its close is the price
     at entry).

    python -m bt.audit --out out/audit
"""
import argparse
import json
import os
import statistics as st
from collections import defaultdict
from datetime import datetime, timezone

from . import db
from . import loss_study as L
from .snapshot import ENTRY_OFFSET


def test_volume(con):
    trades = defaultdict(list)
    for r in con.execute("SELECT ticker, ts, yes_price, count FROM exit_trades"):
        trades[r["ticker"]].append((r["ts"], r["yes_price"], r["count"] or 0))
    close = {r["ticker"]: r["close_ts"] for r in con.execute(
        "SELECT m.ticker, m.close_ts FROM markets m JOIN exit_trades_fetched f USING(ticker)")}
    rows = []
    for t, c in close.items():
        cs = {r["end_ts"]: r for r in con.execute(
            "SELECT end_ts, volume, bid_low, bid_high, ask_low, ask_high FROM candles WHERE ticker=? AND end_ts BETWEEN ? AND ?",
            (t, c - 120, c + 60))}
        tr = trades.get(t, [])
        last_min = sum(n for ts, _, n in tr if c - 60 < ts <= c)
        pre15 = sum(n for ts, _, n in tr if c - 75 < ts <= c - 60)
        rows.append({"ticker": t, "trades_final_minute": last_min, "trades_15s_before_entry": pre15,
                     "candle_end_close": cs[c]["volume"] if c in cs else None,
                     "candle_end_entry": cs[c - 60]["volume"] if c - 60 in cs else None,
                     "candle_end_after_close": cs[c + 60]["volume"] if c + 60 in cs else None})
    act = [r for r in rows if r["trades_final_minute"] > 0 and r["candle_end_close"] is not None]
    exact = sum(abs(r["candle_end_close"] - r["trades_final_minute"]) <= 1e-6 + .01 * r["trades_final_minute"] for r in act)
    # if candles were START-labelled, the entry candle would hold the final minute's trades
    entry_match = sum(r["candle_end_entry"] is not None and abs(r["candle_end_entry"] - r["trades_final_minute"]) <= .01 * r["trades_final_minute"]
                      for r in act)
    after = [r for r in rows if r["candle_end_after_close"] is not None]
    return {"markets": len(rows), "with_final_minute_trades": len(act),
            "candle_ending_at_close_matches_final_minute_volume": exact,
            "entry_candle_matches_final_minute_volume": entry_match,
            "candles_ending_after_close": len(after),
            "examples": act[:5]}


def test_price(con):
    """Trades after entry outside the entry candle's quoted range, vs trades in the 15 s before entry."""
    out = {"after_entry_outside": 0, "after_entry": 0, "before_entry_outside": 0, "before_entry": 0}
    q = con.execute("""SELECT m.ticker, m.close_ts, c.bid_low, c.ask_high FROM markets m
                       JOIN exit_trades_fetched f USING(ticker)
                       JOIN candles c ON c.ticker = m.ticker AND c.end_ts = m.close_ts - 60""").fetchall()
    for r in q:
        lo, hi = r["bid_low"], r["ask_high"]
        if lo is None or hi is None:
            continue
        for t in con.execute("SELECT ts, yes_price FROM exit_trades WHERE ticker=?", (r["ticker"],)):
            k = "after_entry" if t["ts"] > r["close_ts"] - 60 else "before_entry"
            out[k] += 1
            out[k + "_outside"] += not (lo - .005 <= t["yes_price"] <= hi + .005)
    for k in ("after_entry", "before_entry"):
        out[k + "_share_outside"] = round(out[k + "_outside"] / out[k], 4) if out[k] else None
    return out


def test_live(con, live_path):
    if not os.path.exists(live_path):
        return None
    live = json.load(open(live_path))
    d_entry, d_next, n = [], [], 0
    for w in live:
        for l in w["legs"]:
            cs = con.execute("SELECT * FROM candles WHERE ticker=? ORDER BY end_ts", (l["ticker"],)).fetchall()
            m = con.execute("SELECT close_ts FROM markets WHERE ticker=?", (l["ticker"],)).fetchone()
            if not cs or not m:
                continue
            entry = m["close_ts"] - ENTRY_OFFSET
            byend = {c["end_ts"]: c for c in cs}

            def mid(c):
                if c is None or c["bid_close"] is None or c["ask_close"] is None:
                    return None
                x = (c["bid_close"] + c["ask_close"]) / 2
                return x if l["side"] == "yes" else 1 - x
            a, b = mid(byend.get(entry)), mid(byend.get(entry + 60))
            if a is None or b is None:
                continue
            n += 1
            d_entry.append(abs(a - l["p"]))
            d_next.append(abs(b - l["p"]))
    if not n:
        return None
    return {"legs": n,
            "median_abs_gap_entry_candle_c": round(100 * st.median(d_entry), 3),
            "mean_abs_gap_entry_candle_c": round(100 * st.mean(d_entry), 3),
            "median_abs_gap_next_candle_c": round(100 * st.median(d_next), 3),
            "mean_abs_gap_next_candle_c": round(100 * st.mean(d_next), 3),
            "entry_candle_closer": sum(x < y for x, y in zip(d_entry, d_next)),
            "next_candle_closer": sum(x > y for x, y in zip(d_entry, d_next))}


def test_code(con):
    """Re-derive what each feature read and count any candle ending after entry."""
    windows, pre = L.load(con)
    bad_pre = bad_quote = n = 0
    for w in windows:
        for m in w.markets:
            entry = m.close_ts - ENTRY_OFFSET
            n += 1
            bad_quote += m.quote.end_ts > entry
            bad_pre += any(c["end_ts"] > entry for c in pre.get(m.ticker, []))
    return {"markets_checked": n, "entry_quotes_after_entry": bad_quote, "pre_entry_candles_after_entry": bad_pre}


def test_spot():
    from .studies import Spot
    from .fetch_spot import PRODUCTS
    sp = Spot()
    if not sp.ok:
        return None
    con = db.connect()
    gaps = defaultdict(int)
    # only markets the studies use: those with an entry candle
    for r in con.execute("SELECT m.series, m.close_ts FROM markets m JOIN candles c ON c.ticker = m.ticker "
                         "AND c.end_ts = m.close_ts - 60 WHERE m.series IN (%s) ORDER BY RANDOM() LIMIT 20000"
                         % ",".join("?" * len(PRODUCTS)), list(PRODUCTS)):
        p = PRODUCTS[r["series"]]
        e = r["close_ts"] - ENTRY_OFFSET
        i = sp.at(p, e)
        if i is None:
            gaps["no candle"] += 1
        else:
            gaps[f"candle starts {e - sp.d[p][0][i]} s before entry"] += 1
    return dict(gaps)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/audit")
    ap.add_argument("--live", default="out/studies/live_windows.json")
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    con = db.connect()
    res = {"volume": test_volume(con), "price": test_price(con), "live": test_live(con, a.live),
           "code": test_code(con), "spot": test_spot()}
    json.dump(res, open(os.path.join(a.out, "results.json"), "w"), indent=1, default=str)
    print(json.dumps({k: v for k, v in res.items()}, indent=1, default=str))


if __name__ == "__main__":
    main()
