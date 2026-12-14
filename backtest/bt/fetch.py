"""
Download settled 15-minute markets and their 1-minute candles into data/kalshi.db.

  python -m bt.fetch --days 7          # last 7 days (resumes if interrupted)
  python -m bt.fetch --days 180        # extend to 180 days
  python -m bt.fetch --coverage        # only print what's downloaded

Read-only, public endpoints, no API key. Markets settled before Kalshi's
historical cutoff come from /historical/markets; newer ones from /markets.
Candles come from the batch endpoint, one request per 15-minute window.
"""
import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone

from . import db
from .api import Api
from .botlink import DEFAULTS

WINDOW = 900
CANDLE_SPAN = 300  # seconds of candles kept before each close (:10 .. :15)


def ts(iso):
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp())


def fmt(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _num(d, key):
    """Candle value: the batch endpoint uses close_dollars, the archive uses close."""
    if not d:
        return None
    v = d.get(f"{key}_dollars", d.get(key))
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def save_market(con, m, series, source):
    close = ts(m["close_time"])
    opened = ts(m["open_time"]) if m.get("open_time") else None
    if close % WINDOW or (opened is not None and close - opened != WINDOW):
        return False  # not a 15-minute window market
    con.execute(
        "INSERT OR REPLACE INTO markets VALUES (?,?,?,?,?,?,?,?,?)",
        (m["ticker"], series, m["event_ticker"], opened, close, m.get("result") or "",
         m.get("status"), m.get("floor_strike"), source))
    return True


def fetch_markets(api, con, series, start, end, cutoff):
    n = 0
    if end > cutoff:  # recent markets: live endpoint, filtered server-side
        for m in api.paginate("/markets", "markets", {
                "series_ticker": series, "status": "settled", "limit": 200,
                "min_close_ts": max(start, cutoff - 86400), "max_close_ts": end}):
            if start <= ts(m["close_time"]) <= end:
                n += save_market(con, m, series, "live")
    if start < cutoff:  # older markets: archive, newest first
        for m in api.paginate("/historical/markets", "markets", {
                "series_ticker": series, "limit": 200,
                "min_close_ts": start, "max_close_ts": min(end, cutoff)}):
            c = ts(m["close_time"])
            if c < start:
                break
            if c <= end:
                n += save_market(con, m, series, "historical")
    con.commit()
    return n


def fetch_candles(api, con, start, end):
    windows = defaultdict(list)
    for r in con.execute(
            "SELECT ticker, close_ts FROM markets WHERE close_ts BETWEEN ? AND ? "
            "AND close_ts NOT IN (SELECT close_ts FROM windows_fetched)", (start, end)):
        windows[r["close_ts"]].append(r["ticker"])
    todo = sorted(windows)
    t0 = time.time()
    for i, close in enumerate(todo, 1):
        tickers = windows[close]
        got = set()
        for k in range(0, len(tickers), 50):
            data = api.get("/markets/candlesticks", {
                "market_tickers": ",".join(tickers[k:k + 50]), "start_ts": close - CANDLE_SPAN,
                "end_ts": close, "period_interval": 1})
            for m in data.get("markets", []):
                for c in m.get("candlesticks", []):
                    bid, ask = c.get("yes_bid"), c.get("yes_ask")
                    con.execute("INSERT OR REPLACE INTO candles VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                        m["market_ticker"], int(c["end_period_ts"]),
                        _num(bid, "open"), _num(bid, "high"), _num(bid, "low"), _num(bid, "close"),
                        _num(ask, "open"), _num(ask, "high"), _num(ask, "low"), _num(ask, "close"),
                        _num(c, "volume_fp") if "volume_fp" in c else _num(c, "volume")))
                    got.add(m["market_ticker"])
        con.execute("INSERT OR REPLACE INTO windows_fetched VALUES (?,?,?)", (close, len(tickers), len(got)))
        if i % 25 == 0 or i == len(todo):
            con.commit()
            rate = i / max(time.time() - t0, 1e-6)
            print(f"  candles: {i}/{len(todo)} windows ({fmt(close)}), "
                  f"~{(len(todo) - i) / rate / 60:.1f} min left", flush=True)
    con.commit()


def fetch_archive_candles(api, con, start, end):
    """Archived markets the batch endpoint returns nothing for: one request each
    to /historical/markets/{ticker}/candlesticks. Resumable (tries are recorded)."""
    con.execute("CREATE TABLE IF NOT EXISTS archive_tried (ticker TEXT PRIMARY KEY, n INTEGER)")
    todo = [(r["ticker"], r["close_ts"]) for r in con.execute(
        "SELECT ticker, close_ts FROM markets m WHERE source = 'historical' AND close_ts BETWEEN ? AND ? "
        "AND NOT EXISTS (SELECT 1 FROM candles c WHERE c.ticker = m.ticker) "
        "AND ticker NOT IN (SELECT ticker FROM archive_tried) ORDER BY close_ts", (start, end))]
    if not todo:
        return
    print(f"  archive candles: {len(todo)} markets (one request each)", flush=True)
    t0 = time.time()
    for i, (t, close) in enumerate(todo, 1):
        data = api.get(f"/historical/markets/{t}/candlesticks",
                       {"start_ts": close - CANDLE_SPAN, "end_ts": close, "period_interval": 1})
        cs = data.get("candlesticks", [])
        for c in cs:
            bid, ask = c.get("yes_bid"), c.get("yes_ask")
            con.execute("INSERT OR REPLACE INTO candles VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                t, int(c["end_period_ts"]),
                _num(bid, "open"), _num(bid, "high"), _num(bid, "low"), _num(bid, "close"),
                _num(ask, "open"), _num(ask, "high"), _num(ask, "low"), _num(ask, "close"),
                _num(c, "volume_fp") if "volume_fp" in c else _num(c, "volume")))
        con.execute("INSERT OR REPLACE INTO archive_tried VALUES (?, ?)", (t, len(cs)))
        if i % 500 == 0 or i == len(todo):
            con.commit()
            rate = i / max(time.time() - t0, 1e-6)
            print(f"  archive candles: {i}/{len(todo)} ({fmt(close)}), "
                  f"~{(len(todo) - i) / rate / 60:.0f} min left, {1 / api.min_interval:.1f} req/s, "
                  f"{api.limited} rate-limited", flush=True)
    con.commit()


def coverage(con, series_list):
    rows = con.execute("SELECT series, COUNT(*) n, MIN(close_ts) a, MAX(close_ts) b, "
                       "SUM(result = 'yes') y, SUM(result = '') v FROM markets GROUP BY series").fetchall()
    by = {r["series"]: r for r in rows}
    print(f"\n{'series':16} {'markets':>8} {'first':>17} {'last':>17} {'yes%':>6} {'void':>5}")
    for s in series_list:
        r = by.get(s)
        if not r:
            print(f"{s:16} {'0':>8}   (no data)")
            continue
        print(f"{s:16} {r['n']:>8} {fmt(r['a'])[:16]:>17} {fmt(r['b'])[:16]:>17} "
              f"{100 * r['y'] / r['n']:>5.1f}% {r['v']:>5}")
    span = con.execute("SELECT MIN(close_ts) a, MAX(close_ts) b, COUNT(DISTINCT close_ts) w FROM markets").fetchone()
    if not span["a"]:
        return
    expected = (span["b"] - span["a"]) // WINDOW + 1
    present = {r[0] for r in con.execute("SELECT DISTINCT close_ts FROM markets")}
    gaps, start = [], None
    for t in range(span["a"], span["b"] + WINDOW, WINDOW):
        if t not in present and start is None:
            start = t
        elif t in present and start is not None:
            gaps.append((start, t - WINDOW))
            start = None
    cand = con.execute("SELECT COUNT(*) n, SUM(n_with_candles) c, SUM(n_markets) m FROM windows_fetched").fetchone()
    print(f"\nwindows: {span['w']} of {expected} between {fmt(span['a'])} and {fmt(span['b'])}")
    print(f"candles: {cand['n']} windows downloaded, {cand['c'] or 0} of {cand['m'] or 0} markets have candles")
    print(f"gaps (no market in any series): {len(gaps)}")
    for a, b in gaps[:15]:
        print(f"  {fmt(a - WINDOW + 60)[:16]} .. {fmt(b)[11:16]}  ({(b - a) // WINDOW + 1} windows, "
              f"{datetime.fromtimestamp(a, timezone.utc).strftime('%a')})")
    if len(gaps) > 15:
        print(f"  ... {len(gaps) - 15} more")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=float, default=7)
    ap.add_argument("--series", default=",".join(DEFAULTS["SERIES"]))
    ap.add_argument("--db", default=db.DEFAULT_PATH)
    ap.add_argument("--coverage", action="store_true", help="only print coverage")
    ap.add_argument("--archive-only", action="store_true",
                    help="skip market listing and batch candles; only fill missing archive candles")
    args = ap.parse_args(argv)
    series_list = [s for s in args.series.split(",") if s]
    con = db.connect(args.db)
    if not args.coverage:
        api = Api()
        now = int(time.time())
        end = now - now % WINDOW - WINDOW          # last fully closed window
        start = end - int(args.days * 86400)
        cut = api.get("/historical/cutoff").get("market_settled_ts")
        cutoff = ts(cut) if cut else 0
        db.set_meta(con, "historical_cutoff", cut or "")
        coll = api.get("/multivariate_event_collections", {"status": "open", "limit": 200})
        db.set_meta(con, "collections", json.dumps(coll.get("multivariate_contracts", [])))
        print(f"range {fmt(start)} .. {fmt(end)} (archive cutoff {cut})")
        if not args.archive_only:
            for s in series_list:
                n = fetch_markets(api, con, s, start, end, cutoff)
                print(f"  markets: {s:16} {n}", flush=True)
            fetch_candles(api, con, start, end)
        fetch_archive_candles(api, con, start, end)
        db.set_meta(con, "last_fetch", json.dumps({"start": start, "end": end, "at": now}))
        print(f"done: {api.calls} requests")
    coverage(con, series_list)


if __name__ == "__main__":
    sys.exit(main())
