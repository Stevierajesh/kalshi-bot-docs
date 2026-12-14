"""
Settings for the Kalshi 15-minute combo bot.

Anything here can be overridden with an environment variable of the same name
(or a line in a .env file next to this one).
"""
import os

# Which settings file to load. Run a second bot with its own settings via:
#   ENV_FILE=.env.live python bot.py
ENV_FILE = os.environ.get("ENV_FILE", ".env")
try:
    from dotenv import load_dotenv
    _path = ENV_FILE if os.path.isabs(ENV_FILE) else os.path.join(os.path.dirname(__file__), ENV_FILE)
    if os.path.exists(_path):
        load_dotenv(_path)
    elif "ENV_FILE" in os.environ:  # you named a file that isn't there
        raise SystemExit(f"Settings file not found: {_path}")
except ImportError:
    pass


def _env(name, default, cast=str):
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    if cast is bool:
        return raw.strip().lower() in ("1", "true", "yes", "on")
    return cast(raw)


# --- Account / environment -------------------------------------------------
# "demo" uses fake money. Switch to "prod" only when you're ready.
KALSHI_ENV = _env("KALSHI_ENV", "demo")
BASE_URLS = {
    "demo": "https://external-api.demo.kalshi.co/trade-api/v2",
    "prod": "https://external-api.kalshi.com/trade-api/v2",
}
BASE_URL = _env("KALSHI_BASE_URL", BASE_URLS[KALSHI_ENV])
KALSHI_API_KEY_ID = _env("KALSHI_API_KEY_ID", "")
KALSHI_PRIVATE_KEY_PATH = _env("KALSHI_PRIVATE_KEY_PATH", "kalshi-key.pem")

# True = pick the legs and log what it WOULD do, but never create markets,
# RFQs or orders. Set to false to actually trade.
DRY_RUN = _env("DRY_RUN", True, bool)

# --- Strategy --------------------------------------------------------------
# A leg qualifies if the price to buy YES or NO is at least this (0.98 = 98%).
MIN_PROB = _env("MIN_PROB", 0.98, float)

# How a leg's chance is judged: "mid" (midpoint of bid/ask; if nobody is
# selling under $1, the bid alone) or "ask" (only what you can buy now).
SELECT_PRICE_BASIS = _env("SELECT_PRICE_BASIS", "mid")

# Fraction of available balance staked each cycle. 1.0 = every dollar.
BET_FRACTION = _env("BET_FRACTION", 1.0, float)

# When to fire inside each 15-minute window (minute 14, second 0 = 1:14:00
# for the 1:00-1:15 window).
ENTRY_MINUTE = _env("ENTRY_MINUTE", 14, int)
ENTRY_SECOND = _env("ENTRY_SECOND", 0, int)

# 15-minute series to scan. Kalshi changes this lineup over time; the bot
# simply skips any series that has no open market for the current window.
SERIES = [s.strip() for s in _env("SERIES", ",".join([
    # Crypto
    "KXBTC15M", "KXETH15M", "KXSOL15M", "KXXRP15M", "KXDOGE15M",
    "KXBNB15M", "KXHYPE15M", "KXNEAR15M", "KXZEC15M",
    # Commodities
    "KXGOLD15M", "KXSILVER15M", "KXPLATINUM15M", "KXPALLADIUM15M",
    "KXCOPPER15M", "KXWTI15M", "KXNATGAS15M",
    # FX
    "KXEURUSD15M", "KXGBPUSD15M", "KXUSDJPY15M", "KXUSDCAD15M", "KXAUDUSD15M",
])).split(",") if s.strip()]

# --- Combo execution -------------------------------------------------------
# How long to wait for market makers to quote the combo before giving up.
QUOTE_WAIT_SECONDS = _env("QUOTE_WAIT_SECONDS", 8.0, float)

# Reject a combo quote that costs more than (product of leg prices) + this.
# Guards against a maker quoting you a terrible price in the last minute.
MAX_COMBO_PREMIUM = _env("MAX_COMBO_PREMIUM", 0.03, float)

# Reject a combo quote that is more than this much CHEAPER than the legs are
# worth. Off by default (1.0): the side is confirmed correct, and the bot
# checks the filled position and stops if it is ever NO. Set e.g. 0.10 to
# refuse suspiciously cheap quotes.
MAX_COMBO_DISCOUNT = _env("MAX_COMBO_DISCOUNT", 1.0, float)

# Confirmed on demo: accepting "yes" SELLS YES to the maker (you end up holding
# NO). To buy the combo's YES at (1 - no_bid), accept "no".
ACCEPT_SIDE_TO_BUY_YES = _env("ACCEPT_SIDE_TO_BUY_YES", "no")

# If fewer legs qualify than the combo collection's minimum size (e.g. only
# one), place a normal order on the single leg instead of skipping.
SINGLE_LEG_FALLBACK = _env("SINGLE_LEG_FALLBACK", True, bool)

# --- Cash-out monitor --------------------------------------------------------
# After the bet is placed, watch every leg until the window closes. If any
# leg's price on our side falls below EXIT_BELOW, sell the whole position.
EXIT_BELOW = _env("EXIT_BELOW", 0.90, float)
# "mid" = midpoint of that side's bid/ask; "bid" = what buyers pay right now
# (stricter, exits more often on thin books).
EXIT_PRICE_BASIS = _env("EXIT_PRICE_BASIS", "mid")
# A leg must read below EXIT_BELOW on this many checks IN A ROW before the bot
# sells. Filters out one-off glitches (e.g. the book emptying for a moment).
EXIT_CONFIRM_CHECKS = _env("EXIT_CONFIRM_CHECKS", 2, int)
MONITOR_INTERVAL = _env("MONITOR_INTERVAL", 1.0, float)       # seconds between checks
MONITOR_STOP_BEFORE_CLOSE = _env("MONITOR_STOP_BEFORE_CLOSE", 2, int)  # seconds
# Cash-out sell limit. 0.01 = accept any price ("whatever loss").
EXIT_LIMIT_PRICE = _env("EXIT_LIMIT_PRICE", 0.01, float)

# Stop the bot entirely if available balance drops below this many dollars.
# 0 = never stop.
STOP_BELOW_BALANCE = _env("STOP_BELOW_BALANCE", 0.0, float)

# --- Logging ---------------------------------------------------------------
LOG_DIR = _env("LOG_DIR", "logs")
