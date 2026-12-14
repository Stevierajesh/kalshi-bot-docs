"""
What happens to one bet, under explicit, adjustable assumptions.

Kalshi publishes no history of combo quotes or second-by-second books, so every
unknown is a Scenario setting, and the report shows results across a range of
them instead of trusting any single value:

  premium        combo price = estimated fair (product of leg chances) + premium.
                 The bot then accepts it only if it is within its own limits
                 (fair - MAX_COMBO_DISCOUNT .. min(0.99, fair + MAX_COMBO_PREMIUM)).
  quote_prob     chance that any maker quotes at all (decided per window by a
                 fixed seed, so every sizing strategy sees the same windows).
  exit_mode      when the cash-out triggers: 'full' sells everything, 'partial'
                 sells partial_fraction, 'failed' sells nothing (held to settle).
  exit_haircut   combo sale price = product of current leg values - haircut.
  trigger_basis  'estimate': the exit minute's lows (catches brief dips, may
                 overstate triggers; the bot needs 2 low readings 1 s apart);
                 'close': only if still low at the end of the minute (stricter).
  single_fill    'full' or 'volume' (fill capped by the previous minute's volume).
  delay_min      minutes after the close before a payout can be bet again.

Outcomes are per $1 staked (r_now = cash back at the close from a cash-out,
r_settle = payout later), so any stake size can be applied without re-running.
"""
import math
import random
from dataclasses import dataclass, replace

from .botlink import C, bot
from .snapshot import side_range

FEE_RATE = 0.07


def fee_per_contract(p):
    return FEE_RATE * p * (1 - p)


@dataclass(frozen=True)
class Scenario:
    name: str = "central"
    premium: float = 0.0135
    quote_prob: float = 1.0
    exit_mode: str = "partial"      # full / partial / failed
    partial_fraction: float = 0.5
    exit_haircut: float = 0.05
    trigger_basis: str = "estimate"  # estimate / close
    single_fill: str = "volume"     # full / volume
    delay_min: int = 30
    seed: int = 7

    def but(self, **kw):
        return replace(self, **kw)


CENTRAL = Scenario()
OPTIMISTIC = Scenario("optimistic", premium=0.0, exit_mode="full", single_fill="full", delay_min=15)
PESSIMISTIC = Scenario("pessimistic", premium=0.03, quote_prob=0.5, exit_mode="failed", delay_min=60)


@dataclass
class Outcome:
    placed: bool
    reason: str = ""            # why not placed, or 'ok'
    kind: str = ""
    price: float = None         # price paid per contract (before fee)
    max_stake: float = math.inf  # liquidity limit in dollars
    r_now: float = 0.0          # $ back at the close per $ staked (cash-out sale)
    r_settle: float = 0.0       # $ paid at settlement per $ staked
    won: bool = None            # did the position (all legs) win?
    void: bool = False
    triggered: bool = False
    trigger: str = ""
    sold_fraction: float = 0.0


def _quote_available(close_ts, sc):
    if sc.quote_prob >= 1:
        return True
    return random.Random(f"{sc.seed}-{close_ts}").random() < sc.quote_prob


def _leg_values(m, side, sc):
    """(low-estimate value, close value) of our side during the exit minute,
    computed with the bot's own leg_value() and EXIT_PRICE_BASIS."""
    r = side_range(m.exit, side)
    if r is None:
        return None, None
    bid_lo, ask_lo, bid_cl, ask_cl = r
    low = bot.leg_value({f"{side}_bid_dollars": bid_lo, f"{side}_ask_dollars": ask_lo}, side)
    close = bot.leg_value({f"{side}_bid_dollars": bid_cl, f"{side}_ask_dollars": ask_cl}, side)
    return low, close


def _exit_check(plan, mk, sc):
    """Did the monitor trigger? Returns (triggered, description, values)."""
    if C.EXIT_BELOW <= 0:
        return False, "", {}
    vals, trig = {}, None
    for leg in plan.legs:
        low, close = _leg_values(mk[leg.market_ticker], leg.side, sc)
        vals[leg.market_ticker] = (low, close)
        check = low if sc.trigger_basis == "estimate" else close
        if check is not None and check < C.EXIT_BELOW and trig is None:
            trig = f"{leg.market_ticker} {leg.side.upper()} ~{check:.3f}"
    return trig is not None, trig or "", vals


def _won(plan, mk):
    results = [mk[l.market_ticker].result for l in plan.legs]
    if any(r not in ("yes", "no") for r in results):
        return None  # a voided leg
    return all(mk[l.market_ticker].result == l.side for l in plan.legs)


def simulate(plan, window, mk, sc):
    """Outcome of betting on `plan` in `window` (mk = ticker -> Mkt)."""
    if plan.kind not in ("COMBO", "SINGLE"):
        return Outcome(False, plan.kind.lower())
    won = _won(plan, mk)
    if plan.kind == "COMBO":
        fair = plan.fair
        if not _quote_available(window.close_ts, sc):
            return Outcome(False, "no_quote", "COMBO")
        price = round(fair + sc.premium, 3)          # combo quotes use $0.001 steps
        max_cost = getattr(C, "MAX_COMBO_COST", 0.99)
        if hasattr(C, "MAX_COMBO_PREMIUM"):          # older bot code had a premium cap
            max_cost = min(max_cost, fair + C.MAX_COMBO_PREMIUM)
        min_cost = max(0.01, fair - C.MAX_COMBO_DISCOUNT)
        if not (min_cost <= price <= max_cost):
            return Outcome(False, "no_acceptable_quote", "COMBO", price)
        unit = price + fee_per_contract(price)       # RFQ target cost covers price + fee
        contracts_per_dollar = 1 / unit
        max_stake = math.inf
    else:
        leg = plan.legs[0]
        if leg.ask is None:
            return Outcome(False, "no_seller_under_1", "SINGLE")
        price = leg.ask
        unit = price + fee_per_contract(price)
        contracts_per_dollar = 1 / unit
        max_stake = math.inf
        if sc.single_fill == "volume":
            vol = mk[leg.market_ticker].entry_volume or 0
            max_stake = math.floor(vol) * unit
            if max_stake < 1:
                return Outcome(False, "no_fill", "SINGLE", price)

    if won is None:  # voided leg: stake refunded at settlement
        return Outcome(True, "ok", plan.kind, price, max_stake, 0.0, 1.0, None, True)

    triggered, trig, vals = _exit_check(plan, mk, sc)
    sold = 0.0
    r_now = 0.0
    if triggered:
        sold = {"full": 1.0, "partial": sc.partial_fraction, "failed": 0.0}[sc.exit_mode]
        if sold:
            if plan.kind == "COMBO":
                v = 1.0
                for leg in plan.legs:
                    low, close = vals[leg.market_ticker]
                    # the triggering leg at its low, the others at their latest value
                    val = low if trig.startswith(leg.market_ticker + " ") else close
                    v *= val if val is not None else leg.price
                sale = max(0.01, v - sc.exit_haircut)
            else:  # IOC sell at any price hits the best bid
                leg = plan.legs[0]
                bid_lo, _, bid_cl, _ = side_range(mk[leg.market_ticker].exit, leg.side)
                sale = max(0.01, bid_lo if sc.trigger_basis == "estimate" else bid_cl)
            r_now = sold * contracts_per_dollar * (sale - fee_per_contract(sale))
    r_settle = (1 - sold) * contracts_per_dollar * (1.0 if won else 0.0)
    return Outcome(True, "ok", plan.kind, price, max_stake, r_now, r_settle, won, False,
                   triggered, trig, sold)
