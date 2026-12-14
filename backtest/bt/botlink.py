"""
Imports the live bot's own decision functions from ../kalshi-bot/bot.py, so the
backtest picks legs exactly the way the bot does. Nothing in kalshi-bot is
modified: no .env is loaded from it, and no bytecode cache is written into it.

Use `settings(...)` to run with overridden config values; the defaults are the
bot's own config.py defaults (not its .env files).
"""
import contextlib
import os
import sys

KALSHI_BOT_DIR = os.environ.get(
    "KALSHI_BOT_DIR",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "kalshi-bot"))
KALSHI_BOT_DIR = os.path.abspath(KALSHI_BOT_DIR)

# config.py loads ENV_FILE if it exists: point it at an empty file so the bot's
# demo/live .env never leaks into the backtest's settings.
os.environ["ENV_FILE"] = os.devnull
for name in ("KALSHI_ENV", "DRY_RUN", "MIN_PROB", "BET_FRACTION", "SELECT_PRICE_BASIS",
             "EXIT_BELOW", "EXIT_PRICE_BASIS", "EXIT_CONFIRM_CHECKS", "MAX_COMBO_PREMIUM",
             "MAX_COMBO_DISCOUNT", "SINGLE_LEG_FALLBACK", "SERIES", "LOG_DIR"):
    os.environ.pop(name, None)

_saved = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # never write __pycache__ into kalshi-bot
sys.path.insert(0, KALSHI_BOT_DIR)
try:
    import config as C  # noqa: E402  (the bot's config module)
    import bot  # noqa: E402  (the bot's decision functions)
finally:
    sys.path.remove(KALSHI_BOT_DIR)
    sys.dont_write_bytecode = _saved

# The premium cap (MAX_COMBO_PREMIUM) was removed from the bot on Dec 12, 2026;
# MAX_COMBO_COST (0.99) is now its only price limit. Settings the bot no longer
# has are skipped, so the backtest runs against old and new bot code alike.
DEFAULTS = {k: getattr(C, k) for k in (
    "MIN_PROB", "SELECT_PRICE_BASIS", "BET_FRACTION", "EXIT_BELOW", "EXIT_PRICE_BASIS",
    "EXIT_CONFIRM_CHECKS", "MAX_COMBO_PREMIUM", "MAX_COMBO_COST", "MAX_COMBO_DISCOUNT",
    "SINGLE_LEG_FALLBACK", "ACCEPT_SIDE_TO_BUY_YES", "STOP_BELOW_BALANCE", "SERIES",
    "ENTRY_MINUTE", "ENTRY_SECOND") if hasattr(C, k)}


@contextlib.contextmanager
def settings(**overrides):
    """Temporarily override the bot's config values, e.g. settings(MIN_PROB=0.97)."""
    unknown = set(overrides) - set(DEFAULTS)
    if unknown:
        raise KeyError(f"unknown bot settings: {sorted(unknown)}")
    old = {k: getattr(C, k) for k in overrides}
    for k, v in overrides.items():
        setattr(C, k, v)
    try:
        yield C
    finally:
        for k, v in old.items():
            setattr(C, k, v)


def reset():
    for k, v in DEFAULTS.items():
        setattr(C, k, v)
