"""SQLite cache of downloaded market data (data/kalshi.db)."""
import os
import sqlite3

DEFAULT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "kalshi.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS markets (
    ticker TEXT PRIMARY KEY,
    series TEXT NOT NULL,
    event_ticker TEXT NOT NULL,
    open_ts INTEGER,
    close_ts INTEGER NOT NULL,
    result TEXT,              -- 'yes' / 'no' / '' (void)
    status TEXT,
    floor_strike REAL,
    source TEXT               -- 'live' or 'historical' endpoint
);
CREATE INDEX IF NOT EXISTS markets_close ON markets(close_ts);

-- 1-minute candles. end_ts is the END of the minute; the close values are the
-- last quotes before end_ts. NULL = no quote that minute.
CREATE TABLE IF NOT EXISTS candles (
    ticker TEXT NOT NULL,
    end_ts INTEGER NOT NULL,
    bid_open REAL, bid_high REAL, bid_low REAL, bid_close REAL,
    ask_open REAL, ask_high REAL, ask_low REAL, ask_close REAL,
    volume REAL,
    PRIMARY KEY (ticker, end_ts)
);

-- windows whose candles were downloaded (so a restarted download resumes)
CREATE TABLE IF NOT EXISTS windows_fetched (
    close_ts INTEGER PRIMARY KEY,
    n_markets INTEGER,
    n_with_candles INTEGER
);

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


def connect(path=DEFAULT_PATH):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")  # readers can work while a download writes
    con.execute("PRAGMA busy_timeout=30000")
    con.executescript(SCHEMA)
    return con


def set_meta(con, key, value):
    con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, value))
    con.commit()


def get_meta(con, key, default=None):
    row = con.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default
