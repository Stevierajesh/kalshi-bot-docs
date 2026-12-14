"""
Kalshi 15-minute combo bot.

Every 15-minute window, at minute ENTRY_MINUTE (default :14), it:
  1. scans every 15-minute crypto / commodity / FX market closing this window,
  2. keeps each market whose YES or NO price is >= MIN_PROB (default 98c),
  3. bundles those legs into one Kalshi Combo,
  4. stakes BET_FRACTION (default 100%) of available balance on it via RFQ,
  5. watches every leg until the window closes and sells the whole position
     at any price if any leg's price drops below EXIT_BELOW (default 90%).

Run:  python bot.py          (loops forever)
      python bot.py --once   (runs one cycle right now, for testing)
"""
import argparse
import csv
import logging
import math
import os
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone

import config as C
import telemetry as T
from kalshi_client import KalshiClient, KalshiError

log = logging.getLogger("bot")


class WrongSide(Exception):
    """Raised when a combo fill turns out to be NO instead of YES. Stops the bot."""


@dataclass
class Leg:
    series: str
    event_ticker: str
    market_ticker: str
    side: str      # "yes" or "no"
    price: float   # this side's chance (0.98 = 98%), per SELECT_PRICE_BASIS
    exchange_index: int = None  # which Kalshi shard the market trades on
    ask: float = None           # price you could buy this side at now (None = no seller under $1)


# --- time helpers -----------------------------------------------------------
def parse_ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def window_for(now):
    """(window_start, entry_time, window_close) for the window containing `now`."""
    start = now.replace(minute=(now.minute // 15) * 15, second=0, microsecond=0)
    entry = start + timedelta(minutes=C.ENTRY_MINUTE, seconds=C.ENTRY_SECOND)
    return start, entry, start + timedelta(minutes=15)


def next_entry(now):
    _, entry, _ = window_for(now)
    if entry <= now:
        entry += timedelta(minutes=15)
    return entry


# --- leg selection ----------------------------------------------------------
def _price(m, field):
    v = m.get(field)
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def evaluate(market):
    """Best side of a market and its chance, ignoring the threshold.

    Returns (side, chance, buyable_ask, problem). `problem` explains why the
    market has no usable price (None if it has one).

    SELECT_PRICE_BASIS="mid": a side's chance = midpoint of its bid and ask.
    If nobody is selling under $1, the bid alone is used (a 99c bid = 99%),
    so one-sided books aren't inflated toward $1.
    SELECT_PRICE_BASIS="ask": only count what you could buy it for right now.
    """
    status = market.get("status")
    if status not in (None, "", "active", "open"):
        return None, None, None, f"not trading (status={status})"
    best = (None, None, None)
    for side in ("yes", "no"):
        bid = _price(market, f"{side}_bid_dollars")
        ask = _price(market, f"{side}_ask_dollars")
        if bid is not None and bid >= 1.0:
            continue  # a $1.00 bid isn't a real price (dead/halted book)
        buyable_ask = ask if (ask is not None and ask < 1.0) else None
        if C.SELECT_PRICE_BASIS == "ask":
            prob = buyable_ask
        elif bid is not None and buyable_ask is not None:
            prob = (bid + buyable_ask) / 2
        else:
            prob = bid if bid is not None else buyable_ask  # one-sided book
        if prob is not None and (best[1] is None or prob > best[1]):
            best = (side, prob, buyable_ask)
    if best[0] is None:
        return None, None, None, "no usable price (empty or $1.00 book)"
    return (*best, None)


def pick_leg(series, market):
    """Return a Leg if YES or NO is at >= MIN_PROB, else None."""
    side, prob, ask, problem = evaluate(market)
    if problem or prob < C.MIN_PROB:
        return None
    idx = market.get("exchange_index")
    return Leg(series, market["event_ticker"], market["ticker"], side, prob,
               int(idx) if idx is not None else None, ask)


def skip_reason(market):
    side, prob, ask, problem = evaluate(market)
    if problem:
        return problem
    return f"best {side.upper()} {prob:.4f} < {C.MIN_PROB:.2f}"


def log_skip(series, market):
    log.info("  skip %-29s %s", market.get("ticker", series), skip_reason(market))


def scan(client, window_close):
    """Fetch this window's market for every series. Returns (legs, all_markets)."""
    close_ts = int(window_close.timestamp())

    def fetch(series):
        try:
            ms = client.get_markets(series_ticker=series, status="open",
                                    min_close_ts=close_ts - 120,
                                    max_close_ts=close_ts + 120)
        except KalshiError as e:
            log.warning("scan %s failed: %s", series, e)
            return series, []
        ms = [m for m in ms if m.get("close_time") and
              abs((parse_ts(m["close_time"]) - window_close).total_seconds()) <= 5]
        return series, ms

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(fetch, C.SERIES))

    legs, all_markets, skipped = [], [], []
    for series, markets in results:
        if not markets:
            skipped.append((series, None))
        best_per_event = {}
        for m in markets:
            all_markets.append((series, m))
            leg = pick_leg(series, m)
            if leg is None:
                skipped.append((series, m))
            elif (leg.event_ticker not in best_per_event or
                  leg.price > best_per_event[leg.event_ticker].price):
                best_per_event[leg.event_ticker] = leg
        legs.extend(best_per_event.values())
    scan.skipped = skipped  # for logging by run_cycle
    return legs, all_markets


# --- combo construction -----------------------------------------------------
def match_collection(collections, legs):
    """Pick the open combo collection that can hold the most of our legs."""
    best = (None, [], [])
    for col in collections:
        assoc = {e["ticker"]: e for e in col.get("associated_events", [])}
        fits, dropped = [], []
        for leg in legs:
            ev = assoc.get(leg.event_ticker) or assoc.get(leg.series)
            if ev is None:
                dropped.append((leg, "not in collection"))
            elif leg.side == "no" and ev.get("is_yes_only"):
                dropped.append((leg, "event is YES-only in combos"))
            else:
                fits.append(leg)
        size_max = col.get("size_max") or len(fits)
        if len(fits) > size_max:
            fits.sort(key=lambda l: l.price, reverse=True)
            dropped += [(l, f"over collection size_max={size_max}") for l in fits[size_max:]]
            fits = fits[:size_max]
        if len(fits) > len(best[1]):
            best = (col, fits, dropped)
    return best


def combo_fair_price(legs):
    return math.prod(l.price for l in legs)


def fund_shard(client, target):
    """Move all available money onto the `target` shard (API orders are not
    funded automatically). Returns dollars available on that shard."""
    target = target or 0
    bals = client.get_shard_balances()
    moved = 0.0
    for idx, amt in bals.items():
        amt = math.floor(amt * 100) / 100
        if idx != target and amt >= 0.01:
            client.transfer_between_shards(idx, target, amt)
            log.info("moved $%.2f from shard %d to shard %d", amt, idx, target)
            moved += amt
    have = bals.get(target, 0.0)
    if moved:  # transfers are processed asynchronously; wait for them to land
        expected = have + moved
        deadline = time.time() + 5
        while time.time() < deadline:
            have = client.get_shard_balances().get(target, 0.0)
            if have >= expected - 0.01:
                break
            time.sleep(0.3)
    return have


def stake_from(available):
    return math.floor(available * C.BET_FRACTION * 100) / 100


def buy_combo(client, collection, legs):
    """Create combo market, fund its shard, RFQ it, accept best quote."""
    combo_ticker, shard = client.create_mve_market(collection["collection_ticker"], [
        {"market_ticker": l.market_ticker, "event_ticker": l.event_ticker, "side": l.side}
        for l in legs
    ])
    stake = stake_from(fund_shard(client, shard))
    if stake < 1:
        return {"status": "stake_too_small", "combo_ticker": combo_ticker, "stake": stake}
    fair = combo_fair_price(legs)
    max_cost = min(0.99, fair + C.MAX_COMBO_PREMIUM)
    min_cost = max(0.01, fair - C.MAX_COMBO_DISCOUNT)
    log.info("combo %s | %d legs | fair %.4f | acceptable %.4f-%.4f",
             combo_ticker, len(legs), fair, min_cost, max_cost)

    rfq_id = client.create_rfq(combo_ticker, stake)
    deadline = time.time() + C.QUOTE_WAIT_SECONDS
    first_good_at, best, seen = None, None, 0
    try:
        while time.time() < deadline:
            quotes = client.get_quotes(rfq_id)
            seen = max(seen, len(quotes))
            for q in quotes:
                if q.get("status") != "open":
                    continue
                # Cost to us of one combo YES contract = 1 - maker's NO bid.
                yes_cost = 1.0 - float(q["no_bid_dollars"])
                if not (min_cost <= yes_cost <= max_cost):
                    log.info("  ignoring quote at %.4f (outside %.4f-%.4f)",
                             yes_cost, min_cost, max_cost)
                    continue
                if best is None or yes_cost < best[1]:
                    best = (q, yes_cost)
                    first_good_at = first_good_at or time.time()
            # Give other makers ~1.5s to compete once a good quote shows up.
            if best and time.time() - first_good_at >= 1.5:
                break
            time.sleep(0.4)
    except KalshiError:
        try:
            client.delete_rfq(rfq_id)  # don't leave the RFQ open
        except KalshiError:
            pass
        raise
    log.info("received %d quote(s)%s", seen,
             f", best {best[1]:.4f}" if best else ", none acceptable")

    if not best:
        try:
            client.delete_rfq(rfq_id)
        except KalshiError:
            pass
        return {"status": "no_acceptable_quote", "combo_ticker": combo_ticker,
                "fair": fair, "rfq_id": rfq_id}

    quote, yes_cost = best
    client.accept_quote(rfq_id, quote["id"], C.ACCEPT_SIDE_TO_BUY_YES)
    time.sleep(5)  # combos: 3s maker confirm + 1s execution
    final = next((q for q in client.get_quotes(rfq_id) if q["id"] == quote["id"]), quote)
    pos = client.get_position(combo_ticker)
    if final.get("status") == "executed" or pos != 0:
        # Kalshi allows one open RFQ per market, and an RFQ stays open after a
        # fill. Close ours so a cash-out RFQ on this combo can open later.
        try:
            client.delete_rfq(rfq_id)
        except KalshiError:
            pass  # already closed
    if pos < 0:
        log.error("WRONG SIDE: combo %s filled as NO (%s contracts). Stopping the bot. "
                  "Check ACCEPT_SIDE_TO_BUY_YES before restarting.", combo_ticker, pos)
        raise WrongSide(combo_ticker)
    return {"status": final.get("status"), "combo_ticker": combo_ticker, "fair": fair,
            "price": yes_cost, "stake": stake, "rfq_id": rfq_id, "quote_id": quote["id"],
            "contracts_held": pos}


def buy_single(client, leg):
    """Plain IOC order on one leg (used when too few legs for a combo)."""
    if leg.ask is None:
        return {"status": "no_seller_under_1"}
    stake = stake_from(fund_shard(client, leg.exchange_index))
    fee = 0.07 * leg.ask * (1 - leg.ask)
    count = math.floor(stake / (leg.ask + fee))
    if count < 1:
        return {"status": "stake_too_small"}
    if leg.side == "yes":
        side, limit = "bid", leg.ask            # buy YES at its ask
    else:
        side, limit = "ask", 1.0 - leg.ask      # sell YES at (1 - NO ask) = buy NO
    r = client.create_order(leg.market_ticker, side, count, limit,
                            client_order_id=str(uuid.uuid4()))
    return {"status": "order_placed", "ticker": leg.market_ticker, "side": leg.side, "stake": stake,
            "requested": count, "filled": r.get("fill_count"),
            "avg_price": r.get("average_fill_price"), "order_id": r.get("order_id")}


# --- cash-out monitor ---------------------------------------------------------
def leg_value(market, side):
    """Current price of our side of a leg (mid or bid, per EXIT_PRICE_BASIS)."""
    bid = _price(market, f"{side}_bid_dollars")
    ask = _price(market, f"{side}_ask_dollars")
    if C.EXIT_PRICE_BASIS == "bid" or ask is None:
        return bid
    if bid is None:
        return ask
    return (bid + ask) / 2


def monitor(client, position_ticker, legs, window_close, is_combo, buy_rfq_id=None):
    """Watch legs until just before close; cash out if any drops below EXIT_BELOW."""
    stop_at = window_close - timedelta(seconds=C.MONITOR_STOP_BEFORE_CLOSE)
    tickers = ",".join(l.market_ticker for l in legs)
    log.info("monitoring %d legs until %s, exit below %.0f%% (%d checks in a row)",
             len(legs), stop_at.astimezone().strftime("%H:%M:%S"), C.EXIT_BELOW * 100,
             C.EXIT_CONFIRM_CHECKS)
    below = {l.market_ticker: 0 for l in legs}  # consecutive below-threshold reads
    while datetime.now(timezone.utc) < stop_at:
        try:
            ms = {m["ticker"]: m for m in client.get_markets(tickers=tickers)}
        except KalshiError as e:
            log.warning("monitor fetch failed: %s", e)
            ms = {}
        readings = []
        for leg in legs:
            v = leg_value(ms.get(leg.market_ticker, {}), leg.side)
            readings.append((leg, v))
            if v is None:
                continue  # no data this check: neither confirms nor resets
            if v < C.EXIT_BELOW:
                below[leg.market_ticker] += 1
                log.info("  %s %s at %.4f below threshold (%d/%d)", leg.market_ticker,
                         leg.side.upper(), v, below[leg.market_ticker], C.EXIT_CONFIRM_CHECKS)
            else:
                below[leg.market_ticker] = 0
            if below[leg.market_ticker] >= C.EXIT_CONFIRM_CHECKS:
                reason = f"{leg.market_ticker} {leg.side.upper()} at {v:.4f}"
                log.warning("EXIT TRIGGER: %s", reason)
                T.event("exit_trigger", ticker=position_ticker, reason=reason)
                T.update(state="cashing_out")
                return {"exit": "cashed_out", "trigger": reason,
                        **cash_out(client, position_ticker, is_combo,
                                   deadline=window_close.timestamp(), stale_rfq_id=buy_rfq_id)}
        T.update(state="monitoring", monitor={
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "fetch_ok": bool(ms),
            "legs": [{"ticker": l.market_ticker, "side": l.side, "value": v,
                      "below": below.get(l.market_ticker, 0)} for l, v in readings],
        })
        time.sleep(C.MONITOR_INTERVAL)
    return {"exit": "held_to_settlement"}


def cash_out(client, ticker, is_combo, deadline=None, stale_rfq_id=None):
    """Sell the entire position at any price."""
    pos = client.get_position(ticker)
    if pos == 0:
        return {"sold": 0, "note": "no position found"}
    count = abs(pos)
    # Holding YES -> sell YES. Holding NO -> buy YES (closes the NO).
    side, limit = ("ask", C.EXIT_LIMIT_PRICE) if pos > 0 else ("bid", 1 - C.EXIT_LIMIT_PRICE)
    sold, err = 0.0, None
    try:
        r = client.create_order(ticker, side, count, limit, client_order_id=str(uuid.uuid4()))
        sold = float(r.get("fill_count") or 0)
    except KalshiError as e:
        err = str(e)
    remaining = count - sold
    rfq_errors = []
    # Combos may have no public order book; sell the rest by RFQ.
    if remaining > 0 and is_combo and pos > 0:
        rfq_sold, rfq_errors = rfq_sell(client, ticker, remaining, deadline, stale_rfq_id)
        sold += rfq_sold
    out = {"held": count, "sold": sold, "order_error": err}
    if rfq_errors:
        out["rfq_failed_attempts"] = len(rfq_errors)
        out["rfq_errors"] = list(dict.fromkeys(rfq_errors))[:3]  # distinct, first 3
    return out


def rfq_sell(client, ticker, contracts, deadline=None, stale_rfq_id=None):
    """Sell combo YES contracts to the best maker bid, trying again until
    `deadline` (the window close) if no maker quotes or Kalshi refuses.
    Returns (contracts sold, list of errors)."""
    sell_side = "no" if C.ACCEPT_SIDE_TO_BUY_YES == "yes" else "yes"
    deadline = deadline or time.time() + 3
    errors = []
    if stale_rfq_id:  # our buy RFQ, if still open, blocks a new RFQ on this market
        try:
            client.delete_rfq(stale_rfq_id)
        except KalshiError:
            pass  # already closed
    attempt = 0
    while True:
        attempt += 1
        rfq_id = None
        try:
            rfq_id = client.create_rfq(ticker, contracts=contracts)
            wait_until, best = min(time.time() + 3, deadline), None
            while time.time() < wait_until and best is None:
                quotes = [q for q in client.get_quotes(rfq_id) if q.get("status") == "open"]
                if quotes:
                    best = max(quotes, key=lambda q: float(q["yes_bid_dollars"]))
                else:
                    time.sleep(0.3)
            if best:
                client.accept_quote(rfq_id, best["id"], sell_side)
                log.info("RFQ cash-out at %s (attempt %d)", best["yes_bid_dollars"], attempt)
                return contracts, errors
            log.warning("RFQ cash-out attempt %d: no quote", attempt)
            errors.append("no quote")
            client.delete_rfq(rfq_id)
        except KalshiError as e:
            log.warning("RFQ cash-out attempt %d failed: %s", attempt, e)
            errors.append(str(e)[:200])
            T.event("cash_out_error", ticker=ticker, attempt=attempt, error=str(e)[:500])
            if rfq_id:
                try:
                    client.delete_rfq(rfq_id)
                except KalshiError:
                    pass
        if time.time() + 0.5 >= deadline:
            log.error("RFQ cash-out gave up after %d attempts: window closing", attempt)
            return 0.0, errors
        time.sleep(0.5)


# --- logging to CSV ---------------------------------------------------------
CSV_FIELDS = {
    "cycles.csv": ["window_close", "dry_run", "n_legs", "legs", "balance", "stake", "plan", "result", "exit"],
}


def append_csv(name, row):
    os.makedirs(C.LOG_DIR, exist_ok=True)
    path = os.path.join(C.LOG_DIR, name)
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS.get(name, list(row.keys())), restval="")
        if new:
            w.writeheader()
        w.writerow(row)


def finish(row):
    """End of a cycle: one row in cycles.csv, plus the dashboard's copy."""
    append_csv("cycles.csv", {k: (str(v) if isinstance(v, dict) else v) for k, v in row.items()})
    T.event("cycle", **row)
    T.update(last_cycle=row, monitor=None)
    if row.get("balance") is not None:
        T.update(balance=row["balance"], balance_at=datetime.now(timezone.utc).isoformat())


def safe_balance(client):
    """Balance for the dashboard, or None if Kalshi didn't answer."""
    try:
        return client.get_balance_dollars()
    except KalshiError:
        return None


def log_snapshot(window_close, all_markets):
    """Every scanned market's prices at entry time, for backtesting later."""
    now = datetime.now(timezone.utc).isoformat()
    for series, m in all_markets:
        append_csv("snapshots.csv", {
            "logged_at": now, "window_close": window_close.isoformat(),
            "series": series, "ticker": m.get("ticker"),
            "yes_bid": m.get("yes_bid_dollars"), "yes_ask": m.get("yes_ask_dollars"),
            "no_bid": m.get("no_bid_dollars"), "no_ask": m.get("no_ask_dollars"),
            "floor_strike": m.get("floor_strike"), "strike_type": m.get("strike_type"),
        })


# --- one cycle ----------------------------------------------------------------
def run_cycle(client, window_close):
    t0 = time.time()
    T.update(state="scanning", window_close=window_close.isoformat(), next_entry=None,
             legs=[], plan=None, position=None, monitor=None)
    legs, all_markets = scan(client, window_close)
    log_snapshot(window_close, all_markets)
    T.update(legs=[asdict(l) for l in legs])
    T.event("scan", window_close=window_close.isoformat(), n_markets=len(all_markets),
            seconds=round(time.time() - t0, 1), legs=[asdict(l) for l in legs],
            skipped=[{"ticker": series if m is None else m.get("ticker", series),
                      "why": "no open market this window" if m is None else skip_reason(m)}
                     for series, m in getattr(scan, "skipped", [])])
    log.info("scanned %d markets in %.1fs, %d qualify at >= %.0f%%",
             len(all_markets), time.time() - t0, len(legs), C.MIN_PROB * 100)
    for l in legs:
        log.info("  leg  %-29s %-3s chance %.4f | ask %s", l.market_ticker, l.side.upper(),
                 l.price, f"{l.ask:.4f}" if l.ask is not None else "none under $1")
    for series, m in getattr(scan, "skipped", []):
        if m is None:
            log.info("  skip %-29s no open market this window", series)
        else:
            log_skip(series, m)

    row = {"window_close": window_close.isoformat(), "dry_run": C.DRY_RUN,
           "n_legs": len(legs), "legs": ";".join(f"{l.market_ticker}:{l.side}@{l.price:.4f}" for l in legs)}

    if not legs:
        finish({**row, "balance": safe_balance(client), "result": "no qualifying legs"})
        return

    balance = client.get_balance_dollars()
    stake = math.floor(balance * C.BET_FRACTION * 100) / 100
    row.update(balance=balance, stake=stake)
    if stake < 1:
        finish({**row, "result": "stake under $1"})
        log.info("stake $%.2f too small, skipping", stake)
        return

    collections = client.get_mve_collections()
    collection, combo_legs, dropped = match_collection(collections, legs)
    for leg, why in dropped:
        log.info("  dropped %s: %s", leg.market_ticker, why)
    size_min = (collection or {}).get("size_min") or 2

    if collection and len(combo_legs) >= size_min:
        plan = f"COMBO {collection['collection_ticker']} x{len(combo_legs)} legs, fair {combo_fair_price(combo_legs):.4f}"
    elif C.SINGLE_LEG_FALLBACK and any(l.ask is not None for l in legs):
        single = max((l for l in legs if l.ask is not None), key=lambda l: l.price)
        plan = "SINGLE " + single.market_ticker
    else:
        plan = "SKIP (no combo collection fits)"
    log.info("plan: %s | stake $%.2f of $%.2f", plan, stake, balance)
    row["plan"] = plan
    T.update(plan=plan, balance=balance, balance_at=datetime.now(timezone.utc).isoformat())
    T.event("plan", plan=plan, stake=stake, balance=balance,
            dropped=[{"ticker": l.market_ticker, "why": why} for l, why in dropped])

    if C.DRY_RUN or plan.startswith("SKIP"):
        finish({**row, "result": "dry run" if C.DRY_RUN else "skipped"})
        return

    is_combo = plan.startswith("COMBO")
    held_legs = combo_legs if is_combo else [single]
    T.update(state="buying")
    try:
        if is_combo:
            result = buy_combo(client, collection, held_legs)
        else:
            result = buy_single(client, held_legs[0])
    except KalshiError as e:
        result = {"status": "error", "error": str(e)}
    log.info("result: %s", result)
    T.event("buy", is_combo=is_combo, **result)

    exit_info = ""
    if result.get("status") not in ("error", "no_acceptable_quote", "stake_too_small", "cancelled"):
        ticker = result.get("combo_ticker") or held_legs[0].market_ticker
        T.update(state="monitoring", position={"ticker": ticker, "is_combo": is_combo, **result})
        try:
            exit_info = monitor(client, ticker, held_legs, window_close, is_combo,
                                buy_rfq_id=result.get("rfq_id"))
        except KalshiError as e:
            exit_info = {"exit": "monitor_error", "error": str(e)}
        log.info("exit: %s", exit_info)
    finish({**row, "result": result, "exit": exit_info})


# --- main loop ----------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="run one cycle now and exit")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout)])
    if not C.KALSHI_API_KEY_ID:
        sys.exit("Set KALSHI_API_KEY_ID (and KALSHI_PRIVATE_KEY_PATH) in .env first.")

    client = KalshiClient(C.BASE_URL, C.KALSHI_API_KEY_ID, C.KALSHI_PRIVATE_KEY_PATH)
    log.info("settings=%s logs=%s/", C.ENV_FILE, C.LOG_DIR)
    log.info("env=%s dry_run=%s min_prob=%.2f bet_fraction=%.2f entry=:%02d:%02d",
             C.KALSHI_ENV, C.DRY_RUN, C.MIN_PROB, C.BET_FRACTION, C.ENTRY_MINUTE, C.ENTRY_SECOND)
    balance = client.get_balance_dollars()
    log.info("balance $%.2f", balance)
    T.update(state="starting", env=C.KALSHI_ENV, dry_run=C.DRY_RUN, mode="once" if args.once else "loop",
             started_at=datetime.now(timezone.utc).isoformat(), settings=T.settings(),
             balance=balance, balance_at=datetime.now(timezone.utc).isoformat(),
             stop_reason=None, last_error=None, legs=[], plan=None, position=None, monitor=None)
    T.event("start", env=C.KALSHI_ENV, dry_run=C.DRY_RUN, balance=balance,
            mode="once" if args.once else "loop")

    def stopped(reason, level="info"):
        T.update(state="stopped", stop_reason=reason, next_entry=None)
        T.event("stop", reason=reason, level=level)

    try:
        if args.once:
            _, _, close = window_for(datetime.now(timezone.utc))
            try:
                run_cycle(client, close)
            except WrongSide as e:
                stopped(f"wrong-side fill on {e}. Check ACCEPT_SIDE_TO_BUY_YES.", "error")
                raise
            stopped("--once run finished")
            return

        while True:
            now = datetime.now(timezone.utc)
            entry = next_entry(now)
            log.info("next entry %s (in %.0fs)", entry.astimezone().strftime("%H:%M:%S"),
                     (entry - now).total_seconds())
            T.update(state="waiting", next_entry=entry.isoformat(), window_close=None,
                     legs=[], plan=None, position=None, monitor=None)
            time.sleep(max(0, (entry - datetime.now(timezone.utc)).total_seconds()))
            _, _, close = window_for(entry)
            try:
                run_cycle(client, close)
            except WrongSide as e:
                log.error("Bot stopped after a wrong-side fill.")
                stopped(f"wrong-side fill on {e}. Check ACCEPT_SIDE_TO_BUY_YES.", "error")
                return
            except Exception as e:
                log.exception("cycle failed")
                T.update(last_error={"at": datetime.now(timezone.utc).isoformat(), "error": repr(e)})
                T.event("error", error=repr(e), window_close=close.isoformat())
            if C.STOP_BELOW_BALANCE > 0:
                try:
                    bal = client.get_balance_dollars()
                    if bal < C.STOP_BELOW_BALANCE:
                        log.warning("balance $%.2f below STOP_BELOW_BALANCE, stopping", bal)
                        stopped(f"balance ${bal:.2f} below STOP_BELOW_BALANCE "
                                f"${C.STOP_BELOW_BALANCE:.2f}", "warning")
                        return
                except KalshiError:
                    pass
    except KeyboardInterrupt:
        stopped("stopped with Ctrl+C")
        raise


if __name__ == "__main__":
    main()
