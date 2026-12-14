"""
The three evaluations, kept separate on purpose:

  1. predictive  - did selected outcomes win more often than their prices
                   implied? Uses only historical prices and results.
  2. viability   - expected return per $1 bet under many execution assumptions
                   (model-dependent).
  3. survival    - how each sizing strategy's bankroll fares over time
                   (model-dependent).

Plus a chronological parameter sweep: configurations are ranked on the first
60% of windows (calibration), checked on the next 20% (validation), and only
the baseline and the single validation winner are run once on the final 20%
(test), which nothing else ever looks at.
"""
import math
import random
from collections import defaultdict

from .botlink import C, bot, settings
from .execution import CENTRAL, OPTIMISTIC, PESSIMISTIC, Scenario, simulate
from .portfolio import STRATEGIES, Sizing, run
from .snapshot import market_dict
from .strategy import market_index, plan_window

LEG_BINS = [0.90, 0.95, 0.97, 0.98, 0.99, 0.995, 1.0001]
COMBO_BINS = [0.0, 0.80, 0.90, 0.95, 0.97, 0.98, 0.99, 1.0001]


def wilson(k, n, z=1.96):
    if n == 0:
        return (None, None)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def _bin(x, edges):
    for a, b in zip(edges, edges[1:]):
        if a <= x < b:
            return f"{a:.3f}-{min(b, 1):.3f}"
    return None


def _summ(groups):
    out = []
    for key, rows in sorted(groups.items()):
        n = len(rows)
        k = sum(r[1] for r in rows)
        imp = sum(r[0] for r in rows) / n
        lo, hi = wilson(k, n)
        out.append({"group": key, "n": n, "implied": imp, "actual": k / n,
                    "ci_low": lo, "ci_high": hi, "edge": k / n - imp,
                    "significant": lo is not None and (lo > imp or hi < imp)})
    return out


def split(windows, a=0.6, b=0.8):
    n = len(windows)
    i, j = int(n * a), int(n * b)
    return {"calibration": windows[:i], "validation": windows[i:j], "test": windows[j:]}


# --- 1. predictive accuracy ------------------------------------------------------
def leg_records(windows):
    """Every market's best side at entry (bot.evaluate) with chance >= 0.90."""
    recs = []
    for w in windows:
        for m in w.markets:
            if m.quote is None or m.result not in ("yes", "no"):
                continue
            side, prob, ask, problem = bot.evaluate(market_dict(m.ticker, m.event, m.quote))
            if problem or prob is None or prob < LEG_BINS[0]:
                continue
            recs.append({"close_ts": w.close_ts, "series": m.series, "prob": prob, "side": side,
                         "has_seller": ask is not None, "won": m.result == side})
    return recs


def predictive(windows, colls):
    recs = leg_records(windows)
    by_bin, by_seller, by_series = defaultdict(list), defaultdict(list), defaultdict(list)
    for r in recs:
        row = (r["prob"], r["won"])
        by_bin[_bin(r["prob"], LEG_BINS)].append(row)
        if r["prob"] >= C.MIN_PROB:
            by_seller["seller under $1" if r["has_seller"] else "bid only (no seller)"].append(row)
            by_series[r["series"]].append(row)

    combos, by_cbin, by_nlegs = [], defaultdict(list), defaultdict(list)
    exp_multi_fail = obs_multi_fail = 0.0
    for w in windows:
        p = plan_window(w, colls)
        if p.kind != "COMBO":
            continue
        mk = market_index(w)
        res = [mk[l.market_ticker].result for l in p.legs]
        if any(r not in ("yes", "no") for r in res):
            continue
        fails = sum(mk[l.market_ticker].result != l.side for l in p.legs)
        won = fails == 0
        combos.append((p.fair, won, len(p.legs)))
        by_cbin[_bin(p.fair, COMBO_BINS)].append((p.fair, won))
        nl = len(p.legs)
        by_nlegs["2-3" if nl <= 3 else "4-6" if nl <= 6 else "7-10" if nl <= 10 else "11+"].append((p.fair, won))
        # independence check: P(2+ legs fail) if legs were independent at their prices
        q = [1 - l.price for l in p.legs]
        p0 = math.prod(1 - x for x in q)
        p1 = sum(qi * math.prod(1 - qj for j, qj in enumerate(q) if j != i) for i, qi in enumerate(q))
        exp_multi_fail += 1 - p0 - p1
        obs_multi_fail += fails >= 2
    n = len(combos)
    k = sum(c[1] for c in combos)
    return {
        "legs_by_price": _summ(by_bin),
        "legs_by_seller": _summ(by_seller),
        "legs_by_series": _summ(by_series),
        "n_leg_records": len(recs),
        "combos_by_fair": _summ(by_cbin),
        "combos_by_nlegs": _summ(by_nlegs),
        "combos": {"n": n, "wins": k, "implied": (sum(c[0] for c in combos) / n) if n else None,
                   "actual": (k / n) if n else None, "ci": wilson(k, n),
                   "multi_fail_expected": exp_multi_fail, "multi_fail_observed": obs_multi_fail},
    }


# --- 2. viability ----------------------------------------------------------------
PREMIUMS = [-0.01, 0.0, 0.01, 0.0135, 0.02, 0.03]
QUOTE_PROBS = [1.0, 0.75, 0.5]
EXIT_MODES = ["full", "partial", "failed"]


def outcomes_for(windows, colls, sc, max_legs=None, plans=None):
    out = {}
    for w in windows:
        p = plans[w.close_ts] if plans is not None else plan_window(w, colls, max_legs)
        if p.kind in ("COMBO", "SINGLE"):
            out[w.close_ts] = simulate(p, w, market_index(w), sc)
    return out


def flat_stats(outcomes):
    """Every opportunity bet at $1, no compounding: pure per-bet economics."""
    placed = [o for o in outcomes.values() if o.placed and o.max_stake >= 1]
    n = len(placed)
    pnl = [o.r_now + o.r_settle - 1 for o in placed]
    return {
        "opportunities": len(outcomes), "bets": n,
        "combo_bets": sum(o.kind == "COMBO" for o in placed),
        "win_rate": (sum(bool(o.won) for o in placed) / n) if n else None,
        "ev_per_dollar": (sum(pnl) / n) if n else None,
        "total_pnl_per_dollar": sum(pnl),
        "worst": min(pnl) if pnl else None,
        "cashouts": sum(o.sold_fraction > 0 for o in placed),
        "cashout_sold_winner": sum(o.sold_fraction > 0 and bool(o.won) for o in placed),
        "triggers": sum(o.triggered for o in placed),
        "not_placed": _count(o.reason for o in outcomes.values() if not o.placed),
    }


def _count(it):
    d = defaultdict(int)
    for x in it:
        d[x] += 1
    return dict(d)


def viability(windows, colls):
    parts = split(windows)
    plans = {w.close_ts: plan_window(w, colls) for w in windows}
    rows = []
    for prem in PREMIUMS:
        for ex in EXIT_MODES:
            sc = CENTRAL.but(name="grid", premium=prem, exit_mode=ex)
            row = {"premium": prem, "quote_prob": 1.0, "exit_mode": ex}
            for name, ws in [("all", windows)] + list(parts.items()):
                row[name] = flat_stats(outcomes_for(ws, colls, sc, plans=plans))
            rows.append(row)
    avail = []
    for qp in QUOTE_PROBS:
        sc = CENTRAL.but(quote_prob=qp)
        avail.append({"quote_prob": qp, "all": flat_stats(outcomes_for(windows, colls, sc, plans=plans))})
    trig = []
    for basis in ("estimate", "close"):
        for fill in ("full", "volume"):
            sc = CENTRAL.but(trigger_basis=basis, single_fill=fill)
            trig.append({"trigger_basis": basis, "single_fill": fill,
                         "all": flat_stats(outcomes_for(windows, colls, sc, plans=plans))})
    return {"grid": rows, "availability": avail, "trigger_fill": trig}


# --- 3. bankroll survival --------------------------------------------------------
BALANCES = [10, 100, 1000]
DELAYS = [0, 15, 30, 60]


def survival(windows, colls, bootstrap=200):
    plans = {w.close_ts: plan_window(w, colls) for w in windows}
    rows, curves = [], {}
    for sc in (CENTRAL, OPTIMISTIC, PESSIMISTIC):
        outs = outcomes_for(windows, colls, sc, plans=plans)
        delays = DELAYS if sc is CENTRAL else [sc.delay_min]
        for delay in delays:
            for bal in BALANCES:
                for strat in STRATEGIES:
                    r = run(windows, outs, Sizing(strat), bal, delay)
                    rows.append({"scenario": sc.name, "delay": delay, "start": bal, "strategy": strat,
                                 "final_total": r.final_total, "trading": r.final_trading,
                                 "protected": r.protected, "peak": r.peak,
                                 "max_drawdown": r.max_drawdown, "bets": r.bets, "wins": r.wins,
                                 "losses": r.losses, "cashouts": r.cashouts,
                                 "ruined_at": r.ruined_at, "skipped_locked": r.skipped_locked})
                    if sc is CENTRAL and delay == 30 and bal == 100:
                        curves[strat] = r.curve
    boot = bootstrap_ruin(windows, colls, plans, n=bootstrap)
    return {"rows": rows, "curves": curves, "bootstrap": boot}


def bootstrap_ruin(windows, colls, plans, n=200, seed=11):
    """Resample whole days with replacement to estimate ruin odds (central, 30-min delay)."""
    outs = outcomes_for(windows, colls, CENTRAL, plans=plans)
    days = defaultdict(list)
    for w in windows:
        days[w.close_ts // 86400].append(w)
    keys = sorted(days)
    rng = random.Random(seed)
    stats = defaultdict(lambda: {"ruin": 0, "halved": 0, "finals": []})
    for _ in range(n):
        seq, shift = [], 0
        for d in (rng.choice(keys) for _ in keys):
            base = days[d][0].close_ts - days[d][0].close_ts % 86400
            for w in days[d]:  # re-time the day so windows stay in order
                seq.append((w, shift + (w.close_ts - base)))
            shift += 86400
        from .strategy import Window
        ws = [Window(t + 10 ** 9) for _, t in seq]
        o2 = {nw.close_ts: outs[w.close_ts] for (w, _), nw in zip(seq, ws) if w.close_ts in outs}
        for bal in BALANCES:
            for strat in STRATEGIES:
                r = run(ws, o2, Sizing(strat), bal, CENTRAL.delay_min, curve_every=10 ** 9)
                s = stats[(bal, strat)]
                s["ruin"] += r.ruined_at is not None
                s["halved"] += r.final_total < bal / 2
                s["finals"].append(r.final_total)
    out = []
    for (bal, strat), s in sorted(stats.items()):
        f = sorted(s["finals"])
        out.append({"start": bal, "strategy": strat, "p_ruin": s["ruin"] / n,
                    "p_halved": s["halved"] / n, "median_final": f[len(f) // 2],
                    "p5_final": f[int(len(f) * 0.05)], "p95_final": f[int(len(f) * 0.95)]})
    return out


# --- parameter sweep (chronological, no peeking at the test set) -----------------
SWEEP_MIN_PROB = [0.95, 0.96, 0.97, 0.98, 0.99]
SWEEP_EXIT = [0.0, 0.80, 0.85, 0.90, 0.95]
SWEEP_MAX_LEGS = [None, 2, 3, 4, 6, 8]
MIN_BETS = 20


def sweep(windows, colls):
    parts = split(windows)
    results = []
    for mp in SWEEP_MIN_PROB:
        with settings(MIN_PROB=mp):
            for ml in SWEEP_MAX_LEGS:
                plans = {w.close_ts: plan_window(w, colls, ml) for w in windows}
                for ex in SWEEP_EXIT:
                    with settings(EXIT_BELOW=ex):
                        row = {"MIN_PROB": mp, "max_legs": ml, "EXIT_BELOW": ex,
                               "baseline": (mp == 0.98 and ml is None and ex == 0.90)}
                        for name in ("calibration", "validation"):
                            row[name] = flat_stats(outcomes_for(parts[name], colls, CENTRAL, plans=plans))
                        results.append(row)
    ok = [r for r in results if r["calibration"]["bets"] >= MIN_BETS]
    ok.sort(key=lambda r: r["calibration"]["ev_per_dollar"], reverse=True)
    shortlist = ok[:10]
    valid = [r for r in shortlist if r["validation"]["bets"] >= MIN_BETS // 2]
    chosen = max(valid, key=lambda r: r["validation"]["ev_per_dollar"]) if valid else None
    base = next(r for r in results if r["baseline"])
    test = {}
    for label, r in (("baseline", base), ("selected", chosen)):
        if r is None:
            continue
        with settings(MIN_PROB=r["MIN_PROB"], EXIT_BELOW=r["EXIT_BELOW"]):
            test[label] = {"config": {k: r[k] for k in ("MIN_PROB", "max_legs", "EXIT_BELOW")},
                           "test": flat_stats(outcomes_for(parts["test"], colls, CENTRAL,
                                                           max_legs=r["max_legs"]))}
    return {"results": results, "shortlist": shortlist, "chosen": chosen, "baseline": base,
            "test": test, "split_sizes": {k: len(v) for k, v in parts.items()},
            "split_ranges": {k: (v[0].close_ts, v[-1].close_ts) if v else None for k, v in parts.items()}}
