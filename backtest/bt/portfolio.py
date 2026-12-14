"""
Chronological portfolio simulation with four position-sizing strategies.

  original      the bot as configured: stake BET_FRACTION (1.0) of available cash
  percent       stake `fraction` (default 50%) of available cash
  cap           stake min(available cash, cap); profits stay available
  tiered        the live bot's BET_FRACTION_TIERS: BET_FRACTION below each
                threshold, the tier's fraction at or above it (default 20:0.5)
  cap_protect   the trading bankroll is capped: whenever it exceeds `cap`, the
                excess moves to a protected pot that is NEVER used for betting,
                so profits do not refill the bankroll after a loss

Cash from a bet comes back in two parts: a cash-out sale at the close, and the
settlement payout `delay_min` minutes after the close. Until then it can't be
bet, so the bot skips windows (stake under $1), exactly as it does live.
"""
import math
from dataclasses import dataclass, field

from .botlink import C

STRATEGIES = ("original", "percent", "cap", "cap_protect", "tiered")
LABELS = {
    "original": "Original (all-in)",
    "percent": "50% allocation",
    "cap": "Fixed-dollar cap",
    "cap_protect": "Fixed cap + protected profits",
    "tiered": "100% → 50% from $20",
}


@dataclass
class Sizing:
    kind: str = "original"
    fraction: float = 0.5
    cap: float = None           # default: the starting balance
    tiers: tuple = ((20.0, 0.5),)  # for 'tiered': (threshold, fraction), ascending

    def stake(self, available):
        if self.kind == "original":
            s = available * C.BET_FRACTION
        elif self.kind == "tiered":
            frac = C.BET_FRACTION
            for threshold, f in self.tiers:
                if available >= threshold:
                    frac = f
            s = available * frac
        elif self.kind == "percent":
            s = available * self.fraction
        else:
            s = min(available, self.cap)
        return math.floor(round(s * 100, 6)) / 100


@dataclass
class Result:
    strategy: str
    start: float
    final_total: float = 0.0
    final_trading: float = 0.0
    protected: float = 0.0
    peak: float = 0.0
    max_drawdown: float = 0.0       # fraction of peak total equity
    bets: int = 0
    wins: int = 0
    losses: int = 0
    cashouts: int = 0
    voids: int = 0
    skipped_locked: int = 0         # windows skipped because cash was tied up
    not_placed: dict = field(default_factory=dict)
    ruined_at: int = None           # close_ts when betting became impossible
    curve: list = field(default_factory=list)   # (close_ts, total equity)
    trades: list = field(default_factory=list)


def run(windows, outcomes, sizing, start, delay_min, keep_trades=False, curve_every=4):
    """windows: chronological list; outcomes: close_ts -> Outcome (or absent)."""
    if sizing.cap is None and sizing.kind in ("cap", "cap_protect"):
        sizing = Sizing(sizing.kind, sizing.fraction, start)
    res = Result(sizing.kind, start)
    trading, protected = float(start), 0.0
    pending = []  # (release_ts, amount)
    peak = start
    for i, w in enumerate(windows):
        now = w.entry_ts
        if pending:
            keep = []
            for t, amt in pending:
                if t <= now:
                    trading += amt
                else:
                    keep.append((t, amt))
            pending = keep
        if sizing.kind == "cap_protect" and trading > sizing.cap:
            protected += trading - sizing.cap
            trading = sizing.cap
        locked = sum(a for _, a in pending)
        total = trading + locked + protected
        peak = max(peak, total)
        if peak > 0:
            res.max_drawdown = max(res.max_drawdown, (peak - total) / peak)
        if i % curve_every == 0:
            res.curve.append((w.close_ts, round(total, 2)))
        # ruined = it can never bet again: nothing is coming back and the stake
        # it would size is under the bot's $1 minimum (e.g. 50% of $1.80)
        if res.ruined_at is None and locked == 0 and sizing.stake(trading) < 1:
            res.ruined_at = w.close_ts
        o = outcomes.get(w.close_ts)
        if o is None:
            continue
        if not o.placed:
            res.not_placed[o.reason] = res.not_placed.get(o.reason, 0) + 1
            continue
        stake = sizing.stake(trading)
        if C.STOP_BELOW_BALANCE > 0 and trading < C.STOP_BELOW_BALANCE:
            continue
        if stake < 1:
            if locked > 0:
                res.skipped_locked += 1
            continue
        if math.isfinite(o.max_stake):
            stake = min(stake, math.floor(o.max_stake * 100) / 100)
        if stake < 1:
            res.not_placed["no_fill"] = res.not_placed.get("no_fill", 0) + 1
            continue
        trading -= stake
        back_now, back_later = stake * o.r_now, stake * o.r_settle
        if back_now:
            pending.append((w.close_ts, back_now))
        if back_later:
            pending.append((w.close_ts + delay_min * 60, back_later))
        res.bets += 1
        res.cashouts += o.sold_fraction > 0
        if o.void:
            res.voids += 1
        elif o.won:
            res.wins += 1
        else:
            res.losses += 1
        if keep_trades:
            res.trades.append({"close_ts": w.close_ts, "kind": o.kind, "stake": stake,
                               "price": o.price, "won": o.won, "triggered": o.triggered,
                               "sold_fraction": o.sold_fraction,
                               "returned": round(back_now + back_later, 4),
                               "pnl": round(back_now + back_later - stake, 4)})
    trading += sum(a for _, a in pending)
    if sizing.kind == "cap_protect" and trading > sizing.cap:
        protected += trading - sizing.cap
        trading = sizing.cap
    res.final_trading, res.protected = round(trading, 2), round(protected, 2)
    res.final_total = round(trading + protected, 2)
    res.peak = round(max(peak, res.final_total), 2)
    if windows:
        res.curve.append((windows[-1].close_ts, res.final_total))
    return res
