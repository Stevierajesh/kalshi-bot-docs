"""
Load windows from the database and build the bot's plan for each one.

Leg selection and combo matching call the live bot's own functions
(bot.pick_leg, bot.match_collection, bot.combo_fair_price), following the same
steps as bot.run_cycle: one best leg per event; COMBO if the matched collection
holds at least size_min legs; else SINGLE on the best leg with a seller under
$1 (if SINGLE_LEG_FALLBACK); else SKIP.

Combo collections: Kalshi lists a collection's member *events* only for current
windows, so for history we assume membership by series, using today's list
(all 21 bot series are members, none YES-only). This assumption is reported.
"""
import json
from collections import defaultdict
from dataclasses import dataclass, field

from . import db
from .botlink import C, bot
from .snapshot import ENTRY_OFFSET, Quote, entry_quote, market_dict


@dataclass
class Mkt:
    ticker: str
    series: str
    event: str
    close_ts: int
    result: str                 # 'yes' / 'no' / '' (void)
    quote: Quote = None         # entry-time quote (no look-ahead)
    entry_volume: float = None  # contracts traded in the minute before entry
    exit: dict = None           # exit-minute candle (:14 -> :15), used only after a bet


@dataclass
class Window:
    close_ts: int
    markets: list = field(default_factory=list)

    @property
    def entry_ts(self):
        return self.close_ts - ENTRY_OFFSET


@dataclass
class Plan:
    kind: str                   # COMBO / SINGLE / SKIP / NONE
    legs: list = field(default_factory=list)   # bot Leg objects
    collection: str = None
    fair: float = None
    dropped: list = field(default_factory=list)


def load_windows(con, series=None, start=None, end=None):
    """All windows in [start, end], each with its markets' entry quote and exit candle."""
    series = set(series or C.SERIES)
    q = "SELECT * FROM markets WHERE 1=1"
    args = []
    if start is not None:
        q += " AND close_ts >= ?"; args.append(start)
    if end is not None:
        q += " AND close_ts <= ?"; args.append(end)
    mk = {}
    for r in con.execute(q, args):
        if r["series"] in series:
            mk[r["ticker"]] = Mkt(r["ticker"], r["series"], r["event_ticker"], r["close_ts"], r["result"] or "")
    def finish(t, cs):
        m = mk.get(t)
        if m is None:
            return
        entry = m.close_ts - ENTRY_OFFSET
        m.quote = entry_quote(cs, entry)
        before = [c for c in cs if c["end_ts"] <= entry]
        m.entry_volume = before[-1]["volume"] if before else None
        ex = next((c for c in cs if c["end_ts"] == m.close_ts), None)
        m.exit = dict(ex) if ex is not None else None

    # stream candles one market at a time (180 days is ~2M rows)
    lo = min((m.close_ts for m in mk.values()), default=0) - 900
    hi = max((m.close_ts for m in mk.values()), default=0)
    cur, cs = None, []
    for c in con.execute("SELECT * FROM candles WHERE end_ts BETWEEN ? AND ? ORDER BY ticker, end_ts", (lo, hi)):
        if c["ticker"] != cur:
            if cur is not None:
                finish(cur, cs)
            cur, cs = c["ticker"], []
        cs.append(c)
    if cur is not None:
        finish(cur, cs)
    windows = defaultdict(lambda: None)
    for m in mk.values():
        w = windows[m.close_ts] or Window(m.close_ts)
        w.markets.append(m)
        windows[m.close_ts] = w
    return [windows[k] for k in sorted(windows)]


def collections_from_db(con):
    """Today's open collections, reduced to (ticker, size_min, size_max, {series: is_yes_only})."""
    raw = json.loads(db.get_meta(con, "collections", "[]"))
    out = []
    for c in raw:
        ser = {}
        for e in c.get("associated_events", []):
            s = e["ticker"].split("-")[0]
            ser[s] = ser.get(s, False) or bool(e.get("is_yes_only"))
        out.append({"collection_ticker": c["collection_ticker"], "size_min": c.get("size_min"),
                    "size_max": c.get("size_max"), "series": ser})
    return out


def _as_bot_collections(colls, legs):
    """Synthesize the live API's collection format for this window's events."""
    out = []
    for c in colls:
        events = [{"ticker": l.event_ticker, "is_yes_only": c["series"][l.series]}
                  for l in legs if l.series in c["series"]]
        out.append({"collection_ticker": c["collection_ticker"], "size_min": c["size_min"],
                    "size_max": c["size_max"], "associated_events": events})
    return out


def select_legs(window):
    """bot.pick_leg on every market with an entry quote; best leg per event."""
    best = {}
    for m in window.markets:
        if m.quote is None:
            continue
        leg = bot.pick_leg(m.series, market_dict(m.ticker, m.event, m.quote))
        if leg and (leg.event_ticker not in best or leg.price > best[leg.event_ticker].price):
            best[leg.event_ticker] = leg
    return list(best.values())


def plan_window(window, colls, max_legs=None):
    """The bot's plan for this window. max_legs is a NON-baseline variant (None = bot)."""
    legs = select_legs(window)
    if not legs:
        return Plan("NONE")
    collection, combo_legs, dropped = bot.match_collection(_as_bot_collections(colls, legs), legs)
    size_min = (collection or {}).get("size_min") or 2
    if max_legs and len(combo_legs) > max_legs:  # variant: keep the highest-chance legs
        combo_legs = sorted(combo_legs, key=lambda l: l.price, reverse=True)[:max_legs]
    if collection and len(combo_legs) >= size_min:
        return Plan("COMBO", combo_legs, collection["collection_ticker"],
                    bot.combo_fair_price(combo_legs), dropped)
    if C.SINGLE_LEG_FALLBACK and any(l.ask is not None for l in legs):
        single = max((l for l in legs if l.ask is not None), key=lambda l: l.price)
        return Plan("SINGLE", [single], fair=single.price, dropped=dropped)
    return Plan("SKIP", legs, dropped=dropped)


def market_index(window):
    return {m.ticker: m for m in window.markets}
