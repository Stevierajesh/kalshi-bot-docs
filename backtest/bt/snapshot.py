"""
Rebuild what the bot saw, without look-ahead.

Entry (the bot scans at :14:00 of each window, i.e. close - 60s):
  each market's quote = the close of the latest 1-minute candle that ENDS at or
  before the entry time. Nothing later is ever read for selection.

Exit minute (:14 -> :15, the monitor's window):
  the candle ending at the close gives the lows/highs of that minute, used only
  AFTER a bet is placed, to model the cash-out monitor.

The YES quotes come from the candles; NO quotes follow Kalshi's book identity:
  no_bid = 1 - yes_ask,  no_ask = 1 - yes_bid.
A missing ask means nobody was selling (shown by Kalshi as $1.00).
"""
from dataclasses import dataclass

ENTRY_OFFSET = 60  # entry is 60 s before close (:14:00 of the :00-:15 window)


@dataclass
class Quote:
    bid: float      # YES bid (0 if none)
    ask: float      # YES ask (1.0 if none)
    end_ts: int     # end of the candle this came from (<= entry time)


def entry_ts(close_ts, entry_minute=14, entry_second=0):
    return close_ts - 900 + entry_minute * 60 + entry_second


def entry_quote(candles, at_ts):
    """Latest candle ending at or before at_ts -> Quote, or None.
    `candles` is a list of dict rows sorted by end_ts."""
    best = None
    for c in candles:
        if c["end_ts"] > at_ts:
            break  # never look past the entry time
        if c["bid_close"] is not None or c["ask_close"] is not None:
            best = c
    if best is None:
        return None
    bid = best["bid_close"] if best["bid_close"] is not None else 0.0
    ask = best["ask_close"] if best["ask_close"] is not None else 1.0
    return Quote(bid=bid, ask=ask, end_ts=best["end_ts"])


def market_dict(ticker, event_ticker, q):
    """The fields bot.evaluate()/bot.pick_leg() read, in the live API's format."""
    return {
        "ticker": ticker, "event_ticker": event_ticker, "status": "active",
        "yes_bid_dollars": f"{q.bid:.4f}", "yes_ask_dollars": f"{q.ask:.4f}",
        "no_bid_dollars": f"{1 - q.ask:.4f}", "no_ask_dollars": f"{1 - q.bid:.4f}",
    }


def exit_minute(candles, close_ts):
    """The candle covering the final minute (:14 -> :15), or None."""
    for c in candles:
        if c["end_ts"] == close_ts:
            return c
    return None


def side_range(c, side):
    """(bid_low, ask_low, bid_close, ask_close) of one side during the exit minute."""
    if c is None:
        return None
    yb_lo, yb_hi, yb_cl = c["bid_low"], c["bid_high"], c["bid_close"]
    ya_lo, ya_hi, ya_cl = c["ask_low"], c["ask_high"], c["ask_close"]
    if side == "yes":
        return (yb_lo if yb_lo is not None else 0.0, ya_lo if ya_lo is not None else 1.0,
                yb_cl if yb_cl is not None else 0.0, ya_cl if ya_cl is not None else 1.0)
    # NO side mirrors the YES book: its bid low comes from the YES ask high, etc.
    return (1 - ya_hi if ya_hi is not None else 0.0, 1 - yb_hi if yb_hi is not None else 1.0,
            1 - ya_cl if ya_cl is not None else 0.0, 1 - yb_cl if yb_cl is not None else 1.0)
