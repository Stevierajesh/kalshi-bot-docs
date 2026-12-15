"""Download 1-minute spot prices for the crypto underlyings from Coinbase's public API.

Used by the strike-distance and volatility studies (bt/studies.py). Kalshi's 15-minute crypto
markets settle on an index close to Coinbase's price, and the window-open strikes match
Coinbase prices to a few basis points (checked Dec 14 on BTC, NEAR, HYPE, BNB, ZEC).

Only days that have Kalshi candles are fetched, plus the day before each (for 24 h volatility).
Resumable: a (product, day) already in data/spot.db is skipped.

    python -m bt.fetch_spot            # ~9 assets x ~110 days x 5 requests
"""
import sqlite3
import sys
import time
from datetime import datetime, timezone

import requests

PRODUCTS = {"KXBTC15M": "BTC-USD", "KXETH15M": "ETH-USD", "KXSOL15M": "SOL-USD", "KXXRP15M": "XRP-USD",
            "KXDOGE15M": "DOGE-USD", "KXBNB15M": "BNB-USD", "KXHYPE15M": "HYPE-USD",
            "KXNEAR15M": "NEAR-USD", "KXZEC15M": "ZEC-USD"}
URL = "https://api.exchange.coinbase.com/products/{p}/candles"
SPOT_DB = "data/spot.db"


def connect():
    con = sqlite3.connect(SPOT_DB)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE IF NOT EXISTS spot (product TEXT, ts INTEGER, open REAL, high REAL, low REAL, "
                "close REAL, volume REAL, PRIMARY KEY (product, ts))")
    con.execute("CREATE TABLE IF NOT EXISTS spot_days (product TEXT, day INTEGER, n INTEGER, PRIMARY KEY (product, day))")
    return con


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_day(s, con, product, day):
    rows = []
    for k in range(5):  # 5 x 300 minutes covers 1440 minutes (+ overlap)
        start = day * 86400 + k * 18000
        end = min(start + 300 * 60, (day + 1) * 86400)
        for attempt in range(6):
            r = s.get(URL.format(p=product), params={"granularity": 60, "start": iso(start), "end": iso(end)}, timeout=20)
            if r.status_code == 429:
                time.sleep(1 + attempt)
                continue
            r.raise_for_status()
            break
        rows += [(product, int(c[0]), c[3], c[2], c[1], c[4], c[5]) for c in r.json()]
        time.sleep(0.15)
    con.executemany("INSERT OR REPLACE INTO spot VALUES (?,?,?,?,?,?,?)", rows)
    con.execute("INSERT OR REPLACE INTO spot_days VALUES (?,?,?)", (product, day, len(rows)))
    con.commit()
    return len(rows)


def main():
    kdb = sqlite3.connect("data/kalshi.db")
    days = sorted({d for (d,) in kdb.execute(
        "SELECT DISTINCT end_ts/86400 FROM candles WHERE ticker LIKE 'KXBTC15M%'")})
    days = sorted(set(days) | {d - 1 for d in days})
    con = connect()
    done = {(p, d) for p, d in con.execute("SELECT product, day FROM spot_days")}
    todo = [(p, d) for p in PRODUCTS.values() for d in days if (p, d) not in done]
    print(f"{len(days)} days, {len(todo)} product-days to fetch", flush=True)
    s = requests.Session()
    s.headers["User-Agent"] = "backtest-research/1.0"
    for i, (p, d) in enumerate(todo):
        try:
            n = fetch_day(s, con, p, d)
        except Exception as e:  # keep going; a rerun retries the gap
            print(f"{p} {d}: {e}", file=sys.stderr, flush=True)
            continue
        if i % 50 == 0:
            print(f"{i}/{len(todo)} {p} {datetime.fromtimestamp(d * 86400, timezone.utc).date()} {n} rows", flush=True)


if __name__ == "__main__":
    main()
