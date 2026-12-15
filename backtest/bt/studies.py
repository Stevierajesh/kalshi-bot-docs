"""Five historical studies (Dec 14): strike distance, time of day, volatility, combos vs singles,
execution economics.

Legs are chosen with the bot's own functions (MIN_PROB 0.98, as loss_study.py), then each study
looks at three leg sets:
  old   - every leg at 98%+ (the bot until Dec 14)
  live  - rule C, live since Dec 14: MIN_PROB 0.99, drop legs under 99.9% that dipped below 98%
          in the minute before entry
  97    - the proposed looser cutoff (dip line at 97%)

Price models for a combo (cheapest maker quote):
  mid+1.35c  the old backtest assumption (fair from mid prices + 1.35c)
  ask        product of each leg's ASK at entry (what makers quoted live: median +0.2c over it)
  ask+live   product of asks + a residual drawn from the 197 live windows (bootstrap)
A quote above 99c means no bet, as live. Fee: 0.07 x C x P x (1-P), rounded up to the cent per
order, at a $20 stake.

Needs data/spot.db (python -m bt.fetch_spot) for the crypto spot prices and
out/studies/live_windows.json (python -m bt.live_econ ...) for the live quotes.

    python -m bt.studies --out out/studies
"""
import argparse
import bisect
import json
import math
import os
import random
import sqlite3
import statistics as st
from collections import defaultdict
from datetime import datetime, timezone

from . import db
from . import loss_study as L
from .fetch_spot import PRODUCTS, SPOT_DB
from .snapshot import ENTRY_OFFSET
from .strategy import collections_from_db, plan_window

ET = L.ET
STAKE = 20.0
CAP = 0.99
random.seed(7)


# --- helpers ------------------------------------------------------------------
def fee(stake, q):
    c = stake / q
    return math.ceil(round(0.07 * c * q * (1 - q) * 100, 6)) / 100


def ret(q, won, stake=STAKE):
    """Return per $1 spent (stake + order fee) when buying at q: a loss is exactly -100%."""
    f = fee(stake, q)
    return ((stake / q if won else 0.0) - stake - f) / (stake + f)


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def pct(x, d=2):
    return None if x is None else round(100 * x, d)


# --- data ---------------------------------------------------------------------
class Spot:
    """1-minute Coinbase closes per product, with prefix sums of log returns for fast volatility."""

    def __init__(self, path=SPOT_DB):
        self.ok = os.path.exists(path)
        self.d = {}
        if not self.ok:
            return
        con = sqlite3.connect(path)
        for p in PRODUCTS.values():
            rows = con.execute("SELECT ts, low, high, close FROM spot WHERE product=? ORDER BY ts", (p,)).fetchall()
            ts = [r[0] for r in rows]
            cl = [r[3] for r in rows]
            s1, s2 = [0.0], [0.0]
            for i in range(1, len(cl)):
                x = math.log(cl[i] / cl[i - 1])
                s1.append(s1[-1] + x)
                s2.append(s2[-1] + x * x)
            self.d[p] = (ts, rows, s1, s2)

    def at(self, p, t):
        """Index of the last candle STARTING before t (its close is the price at t)."""
        ts = self.d[p][0]
        i = bisect.bisect_left(ts, t) - 1
        return i if i >= 0 and t - ts[i] <= 180 else None

    def vol(self, p, i, k):
        """Stdev of the k 1-minute log returns ending at candle i."""
        _, _, s1, s2 = self.d[p]
        if i is None or i - k < 0:
            return None
        a, b = s1[i] - s1[i - k], s2[i] - s2[i - k]
        v = (b - a * a / k) / (k - 1)
        return math.sqrt(v) if v > 0 else None


def strike_vol(con):
    """Per market ticker: stdev of 15-minute log changes of the window-open strike, over the 16 / 96
    windows before this one (known at entry: each strike is the price when its window opened)."""
    out = {}
    by = defaultdict(list)
    for r in con.execute("SELECT ticker, series, close_ts, floor_strike FROM markets WHERE floor_strike > 0"):
        by[r["series"]].append((r["close_ts"], r["floor_strike"], r["ticker"]))
    for s, rows in by.items():
        rows.sort()
        rets = []  # (close_ts, log return from previous window's strike to this one's)
        for (t0, k0, _), (t1, k1, tk) in zip(rows, rows[1:]):
            rets.append(math.log(k1 / k0) if t1 - t0 == 900 else None)
            ok4 = [x for x in rets[-16:] if x is not None]
            ok24 = [x for x in rets[-96:] if x is not None]
            out[tk] = (st.pstdev(ok4) if len(ok4) >= 8 else None, st.pstdev(ok24) if len(ok24) >= 48 else None)
    return out


def build(con, spot):
    colls = collections_from_db(con)
    windows, pre = L.load(con)
    strikes = {r["ticker"]: r["floor_strike"] for r in con.execute("SELECT ticker, floor_strike FROM markets")}
    svol = strike_vol(con)
    recs = []
    check = [0, 0]  # spot vs settlement agreement (crypto), for validation
    for w in windows:
        plan = plan_window(w, colls)
        if plan.kind not in ("COMBO", "SINGLE"):
            continue
        idx = {m.ticker: m for m in w.markets}
        legs = []
        for leg in plan.legs:
            m = idx[leg.market_ticker]
            if m.result not in ("yes", "no"):
                legs = None
                break
            f = L.leg_features(leg, m, pre.get(m.ticker, []))
            q = m.quote
            ask = q.ask if leg.side == "yes" else 1 - q.bid
            f["ask"] = ask if ask < 0.9999 else 1.0
            f["strike"] = strikes.get(m.ticker)
            f["sv4h"], f["sv24h"] = svol.get(m.ticker, (None, None))
            f.update(spot_features(spot, f, m, check))
            legs.append(f)
        if legs:
            recs.append({"close_ts": w.close_ts, "kind": plan.kind, "legs": legs})
    return recs, check


def spot_features(spot, f, m, check):
    p = PRODUCTS.get(f["series"])
    out = {"dist_bp": None, "z": None, "close5_bp": None, "sig1h": None, "sig24h": None}
    if not spot.ok or p is None or p not in spot.d or not f["strike"]:
        return out
    entry = m.close_ts - ENTRY_OFFSET
    i = spot.at(p, entry)
    if i is None:
        return out
    ts, rows, _, _ = spot.d[p]
    k = f["strike"]
    sign = 1 if f["side"] == "yes" else -1
    px = rows[i][3]
    out["dist_bp"] = sign * math.log(px / k) * 1e4
    # closest approach to the strike over the 5 minutes before entry (from the candle highs/lows)
    near = []
    for j in range(max(0, i - 4), i + 1):
        lo, hi = rows[j][1], rows[j][2]
        worst = lo if sign == 1 else hi
        near.append(sign * math.log(worst / k) * 1e4)
    out["close5_bp"] = min(near)
    s1, s24 = spot.vol(p, i, 60), spot.vol(p, i, 1440)
    out["sig1h"], out["sig24h"] = s1, s24
    if s1:
        out["z"] = out["dist_bp"] / 1e4 / s1  # distance in 1-minute standard deviations
    j = spot.at(p, m.close_ts)
    if j is not None:
        fin = rows[j][3]
        if abs(math.log(fin / k)) > 5e-4:  # skip near-ties, where index vs Coinbase can differ
            check[0] += 1
            check[1] += (fin > k) == (m.result == "yes")
    return out


# --- leg sets -------------------------------------------------------------------
def rule_old(legs):
    return legs


def rule_cut(cut):
    return lambda legs: [l for l in legs if l["p"] >= .99 and (l["p"] >= .999 or l["low1"] is None or l["low1"] >= cut)]


RULES = {"old": rule_old, "live": rule_cut(.98), "97": rule_cut(.97)}


# --- price models ----------------------------------------------------------------
PA_EDGES = (.97, .98, .99, .995)


def pa_bucket(pa):
    return bisect.bisect_right(PA_EDGES, pa)


def resid_bucket(resid, pa):
    """Live residuals (quote - product of asks) from windows in the same ask-product bucket."""
    b = pa_bucket(pa)
    return [r for p, r in resid if pa_bucket(p) == b]


def resid_median(resid):
    return st.median(r for _, r in resid)
def fair_mid(legs):
    x = 1.0
    for l in legs:
        x *= l["p"]
    return x


def prod_ask(legs):
    x = 1.0
    for l in legs:
        x *= l["ask"]
    return x


def combo_outcomes(legs, model, resid):
    """List of (weight, return) for one combo; an empty list means no bet."""
    won = all(l["won"] for l in legs)
    if model == "mid+1.35c":
        qs = [fair_mid(legs) + .0135]
    elif model == "mid+3c":
        qs = [fair_mid(legs) + .03]
    elif model == "ask":
        qs = [prod_ask(legs)]
    elif model == "ask+median":
        qs = [prod_ask(legs) + resid_median(resid)]
    else:  # ask+live: every live residual from windows with a similar ask product, equally weighted
        pa = prod_ask(legs)
        qs = [pa + r for r in resid_bucket(resid, pa)]
    n = len(qs)
    return [(1 / n, ret(max(q, .01), won)) for q in qs if q <= CAP + 1e-9]


def run_combos(recs, rule, model, resid, fill=1.0, split=None):
    """Expected bets / losses / EV over windows. split: None, 'first60' or 'last40'."""
    days = sorted({r["close_ts"] // 86400 for r in recs})
    cut = days[int(len(days) * .6)] * 86400
    bets = loss = ev = 0.0
    nwin = 0
    per_day = defaultdict(float)
    for r in recs:
        if split == "first60" and r["close_ts"] >= cut or split == "last40" and r["close_ts"] < cut:
            continue
        legs = rule(r["legs"])
        if len(legs) < 2:
            continue
        nwin += 1
        won = all(l["won"] for l in legs)
        for wgt, x in combo_outcomes(legs, model, resid):
            wgt *= fill
            bets += wgt
            loss += wgt * (not won)
            ev += wgt * x
            per_day[r["close_ts"] // 86400] += wgt * x
    nd = len([d for d in days if split is None or (split == "first60") == (d * 86400 < cut)])
    return {"combo_windows": nwin, "bettable_share": pct(bets / nwin if nwin else 0, 1), "bets": round(bets, 1), "losses": round(loss, 2), "bets_per_loss": round(bets / loss) if loss else None,
            "ev_per_bet": pct(ev / bets if bets else 0), "bets_per_day": round(bets / nd, 1),
            "ev_per_day_flat": pct(ev / nd)}


# --- study 1: strike distance ---------------------------------------------------
def bucket_table(rows, key, edges, fmt="{:g}"):
    out = []
    lost_all = sum(1 for r in rows if not r["won"])
    labs = [f"< {fmt.format(edges[0])}"] + [f"{fmt.format(a)}-{fmt.format(b)}" for a, b in zip(edges, edges[1:])] + [f">= {fmt.format(edges[-1])}"]
    bounds = [(-1e18, edges[0])] + list(zip(edges, edges[1:])) + [(edges[-1], 1e18)]
    for lab, (a, b) in zip(labs, bounds):
        sel = [r for r in rows if r[key] is not None and a <= r[key] < b]
        k = sum(1 for r in sel if not r["won"])
        lo, hi = wilson(k, len(sel))
        out.append({"bin": lab, "legs": len(sel), "lost": k, "fail_rate": pct(k / len(sel) if sel else 0, 3),
                    "ci95": [pct(lo, 3), pct(hi, 3)], "share_of_losses": pct(k / lost_all if lost_all else 0, 1)})
    return out


def quantiles(xs, qs=(.1, .25, .5, .75, .9)):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    return {f"p{int(q * 100)}": round(xs[min(len(xs) - 1, int(q * len(xs)))], 2) for q in qs}


def study_strike(recs, resid):
    legs = [l for r in recs if r["kind"] == "COMBO" for l in r["legs"] if l["dist_bp"] is not None]
    lost = [l for l in legs if not l["won"]]
    won = [l for l in legs if l["won"]]
    res = {"crypto_legs": len(legs), "lost": len(lost),
           "distance_bp_losers": quantiles([l["dist_bp"] for l in lost]),
           "distance_bp_winners": quantiles([l["dist_bp"] for l in won]),
           "z_losers": quantiles([l["z"] for l in lost]), "z_winners": quantiles([l["z"] for l in won]),
           "closest5_bp_losers": quantiles([l["close5_bp"] for l in lost]),
           "closest5_bp_winners": quantiles([l["close5_bp"] for l in won]),
           "by_distance_bp": bucket_table(legs, "dist_bp", [2, 5, 10, 20, 50]),
           "by_z": bucket_table(legs, "z", [1, 2, 3, 5, 8]),
           "by_closest5_bp": bucket_table(legs, "close5_bp", [0, 5, 10, 20, 50])}
    # does distance add anything once the live filter has run?
    kept = [l for r in recs if r["kind"] == "COMBO" for l in RULES["live"](r["legs"]) if l["z"] is not None]
    res["live_filter_kept_by_z"] = bucket_table(kept, "z", [2, 3, 5, 8])
    res["by_entry_chance_and_z"] = {}
    for lab, a, b in (("98-99%", .98, .99), ("99-99.9%", .99, .999), ("99.9%+", .999, 2)):
        sel = [l for l in legs if a <= l["p"] < b]
        res["by_entry_chance_and_z"][lab] = bucket_table(sel, "z", [2, 3, 5])
    # rule: on top of the live filter, also drop crypto legs within k sigma of the strike
    res["rules"] = []
    for k in (None, 1.5, 2, 3, 4):
        def rule(legs, k=k):
            keep = RULES["live"](legs)
            return keep if k is None else [l for l in keep if l["z"] is None or l["z"] >= k]
        row = {"rule": "live" if k is None else f"live + drop crypto legs with z < {k}"}
        for s in (None, "first60", "last40"):
            row[s or "all"] = run_combos(recs, rule, "ask+live", resid, split=s)
        res["rules"].append(row)
    return res


# --- study 2: time of day -----------------------------------------------------------
def et(ts):
    return datetime.fromtimestamp(ts, timezone.utc).astimezone(ET)


def period_of(ts):
    t = et(ts)
    night = t.hour >= 21 or t.hour < 8
    wk = t.weekday() >= 5 or (t.weekday() == 4 and t.hour >= 17) or (t.weekday() == 6 and t.hour < 18)
    return ("night 9PM-8AM" if night else "day 8AM-9PM"), ("weekend" if wk else "weekday")


def study_time(recs, resid):
    res = {"legs_by_hour": [], "combos": {}}
    for rname in ("old", "live"):
        rule = RULES[rname]
        groups = defaultdict(lambda: {"combos": 0, "lost": 0, "ev": 0.0, "bets": 0.0, "q_minus_mid": []})
        for r in recs:
            legs = rule(r["legs"])
            if len(legs) < 2:
                continue
            won = all(l["won"] for l in legs)
            night, wk = period_of(r["close_ts"])
            outs = combo_outcomes(legs, "ask+live", resid)
            for g in (night, wk, f"{night}, {wk}", "all"):
                G = groups[g]
                G["combos"] += 1
                G["lost"] += not won
                G["bets"] += sum(w for w, _ in outs)
                G["ev"] += sum(w * x for w, x in outs)
                G["q_minus_mid"].append(prod_ask(legs) - fair_mid(legs))
        rows = []
        for g, G in sorted(groups.items()):
            lo, hi = wilson(G["lost"], G["combos"])
            rows.append({"period": g, "combos": G["combos"], "lost": G["lost"],
                         "loss_rate": pct(G["lost"] / G["combos"]), "ci95": [pct(lo), pct(hi)],
                         "bettable_share": pct(G["bets"] / G["combos"], 1),
                         "ev_per_bet_ask_live": pct(G["ev"] / G["bets"]) if G["bets"] else None,
                         "median_ask_over_mid_c": round(100 * st.median(G["q_minus_mid"]), 2)})
        res["combos"][rname] = rows
    # legs by hour, crypto only (same markets every hour, so the mix can't explain a difference)
    for cat in ("crypto", "all"):
        hrs = defaultdict(lambda: [0, 0])
        for r in recs:
            for l in r["legs"]:
                if cat == "all" or l["category"] == "crypto":
                    h = et(l["close_ts"]).hour
                    hrs[h][0] += 1
                    hrs[h][1] += not l["won"]
        nt = [hrs[h] for h in hrs if h >= 21 or h < 8]
        dy = [hrs[h] for h in hrs if 8 <= h < 21]
        for lab, g in (("night 9PM-8AM", nt), ("day 8AM-9PM", dy)):
            n, k = sum(x[0] for x in g), sum(x[1] for x in g)
            lo, hi = wilson(k, n)
            res.setdefault("legs_night_vs_day", []).append({"set": cat, "period": lab, "legs": n, "lost": k,
                                                            "fail_rate": pct(k / n, 3), "ci95": [pct(lo, 3), pct(hi, 3)]})
        res["legs_by_hour"].append({"set": cat, "rows": [{"hour": h, "legs": n, "lost": k, "fail_rate": pct(k / n, 3)}
                                                         for h, (n, k) in sorted(hrs.items())]})
    return res


# --- study 3: volatility -------------------------------------------------------------
def ranks_within(rows, key, group):
    """Percentile of each row's key within its group (e.g. asset). Association only."""
    by = defaultdict(list)
    for r in rows:
        if r[key] is not None:
            by[r[group]].append(r[key])
    for v in by.values():
        v.sort()
    for r in rows:
        v = by.get(r[group])
        r[key + "_pct"] = bisect.bisect_left(v, r[key]) / len(v) if r[key] is not None and v else None


def study_vol(recs, resid):
    legs = [l for r in recs if r["kind"] == "COMBO" for l in r["legs"]]
    for l in legs:
        l["regime"] = l["sig1h"] / l["sig24h"] if l["sig1h"] and l["sig24h"] else None
        l["sregime"] = l["sv4h"] / l["sv24h"] if l["sv4h"] and l["sv24h"] else None
    ranks_within(legs, "sig1h", "series")
    ranks_within(legs, "sv4h", "series")
    crypto = [l for l in legs if l["category"] == "crypto"]
    q5 = [.2, .4, .6, .8]
    res = {"crypto_sig1h_quintile": bucket_table(crypto, "sig1h_pct", q5),
           "crypto_regime_1h_over_24h": bucket_table(crypto, "regime", [.6, .8, 1.0, 1.25, 1.6]),
           "all_strikevol_4h_quintile": bucket_table(legs, "sv4h_pct", q5),
           "all_strike_regime_4h_over_24h": bucket_table(legs, "sregime", [.6, .8, 1.0, 1.25, 1.6])}
    kept = [l for r in recs if r["kind"] == "COMBO" for l in RULES["live"](r["legs"])]
    res["live_kept_strike_regime"] = bucket_table(kept, "sregime", [.8, 1.0, 1.25, 1.6])
    res["live_kept_crypto_regime"] = bucket_table([l for l in kept if l["category"] == "crypto"], "regime", [.8, 1.0, 1.25, 1.6])
    res["by_category_strike_regime"] = {c: bucket_table([l for l in legs if l["category"] == c], "sregime", [.8, 1.25, 1.6])
                                        for c in ("crypto", "metal", "energy", "fx")}
    res["rules"] = []
    for th in (None, 2.0, 1.6, 1.25):
        def rule(ls, th=th):
            keep = RULES["live"](ls)
            return keep if th is None else [l for l in keep if l.get("sregime") is None or l["sregime"] < th]
        row = {"rule": "live" if th is None else f"live + drop legs whose 4h vol is >= {th}x their 24h vol"}
        for s in (None, "first60", "last40"):
            row[s or "all"] = run_combos(recs, rule, "ask+live", resid, split=s)
        res["rules"].append(row)
    return res


# --- study 4: combos vs singles -------------------------------------------------------
def kelly(rs, ws=None):
    ws = ws or [1.0] * len(rs)
    tot = sum(ws)
    best = (0.0, 0.0)
    for f in [i / 100 for i in range(1, 101)]:
        if any(1 + f * x <= 0 for x in rs):
            g = -1e9
        else:
            g = sum(w * math.log(1 + f * x) for w, x in zip(ws, rs)) / tot
        if g > best[1]:
            best = (f, g)
    return best


def summarize(bets, days):
    """bets: list of (day, weight, return)."""
    W = sum(w for _, w, _ in bets)
    if not W:
        return {"bets": 0}
    m = sum(w * x for _, w, x in bets) / W
    sd = math.sqrt(sum(w * (x - m) ** 2 for _, w, x in bets) / W)
    lossw = sum(w for _, w, x in bets if x < -0.5)
    byday = defaultdict(float)
    for d, w, x in bets:
        byday[d] += w * x
    daily = [byday.get(d, 0.0) for d in days]
    eq, peak, mdd = 0.0, 0.0, 0.0
    for d in days:
        eq += byday.get(d, 0.0)
        peak = max(peak, eq)
        mdd = max(mdd, peak - eq)
    kf, kg = kelly([x for _, _, x in bets], [w for _, w, _ in bets])
    half = sum(w * math.log(1 + .5 * x) for _, w, x in bets) / W
    return {"bets": round(W), "bets_per_day": round(W / len(days), 1), "bets_per_loss": round(W / lossw) if lossw else None,
            "mean_ret": pct(m, 3), "sd_ret": pct(sd, 2), "sharpe_per_bet": round(m / sd, 3) if sd else None,
            "daily_mean_flat$1": round(st.mean(daily), 3), "daily_sd_flat$1": round(st.pstdev(daily), 3),
            "daily_sharpe": round(st.mean(daily) / st.pstdev(daily), 3) if st.pstdev(daily) else None,
            "worst_day_flat$1": round(min(daily), 2), "max_drawdown_flat$1": round(mdd, 2),
            "kelly_fraction": kf, "kelly_growth_per_bet_pct": round(100 * kg, 4),
            "half_stake_log_growth_per_bet_pct": round(100 * half, 4)}


def study_singles(recs, resid):
    days = sorted({r["close_ts"] // 86400 for r in recs})
    med = resid_median(resid)
    res = {}
    for rname in ("old", "live"):
        rule = RULES[rname]
        S = defaultdict(list)
        for r in recs:
            d = r["close_ts"] // 86400
            legs = rule(r["legs"])
            if not legs:
                continue
            buyable = [l for l in legs if l["ask"] < .9999]
            if len(legs) >= 2:
                won = all(l["won"] for l in legs)
                for name, q in (("combo @ product of asks + median live residual", prod_ask(legs) + med),
                                ("combo @ mid + 1.35c (old backtest)", fair_mid(legs) + .0135)):
                    if q <= CAP:
                        S[name].append((d, 1.0, ret(q, won)))
                for w, x in combo_outcomes(legs, "ask+live", resid):
                    S["combo @ product of asks + live residual (bootstrap)"].append((d, w, x))
            if buyable:
                safest = max(buyable, key=lambda l: (l["p"], -l["ask"]))
                S["single: safest leg at its ask"].append((d, 1.0, ret(safest["ask"], safest["won"])))
                cheap = min(buyable, key=lambda l: l["ask"])
                S["single: cheapest leg at its ask"].append((d, 1.0, ret(cheap["ask"], cheap["won"])))
                xs = [ret(l["ask"], l["won"], STAKE / len(buyable)) for l in buyable]
                S["basket: stake split over every buyable leg"].append((d, 1.0, sum(xs) / len(xs)))
                for l in buyable:
                    S["every buyable leg as its own bet"].append((d, 1.0, ret(l["ask"], l["won"])))
        res[rname] = {k: summarize(v, days) for k, v in S.items()}
    # how often a single leg can be bought below $1 at all
    allk = [l for r in recs for l in r["legs"]]
    res["buyable_share_by_chance"] = []
    for lab, a, b in (("98-99%", .98, .99), ("99-99.9%", .99, .999), ("99.9%+", .999, 2)):
        sel = [l for l in allk if a <= l["p"] < b]
        res["buyable_share_by_chance"].append({"chance": lab, "legs": len(sel),
                                               "ask_below_1": pct(sum(l["ask"] < .9999 for l in sel) / len(sel), 1),
                                               "median_ask": st.median(l["ask"] for l in sel)})
    return res


# --- study 5: execution economics ----------------------------------------------------------
def live_side(live):
    W = [w for w in live if w["quotes"]]
    res = {"windows": len(live)}
    from collections import Counter
    res["status"] = dict(Counter(w["status"] for w in live))
    resid_ask = [min(w["quotes"]) - prod_ask(legs_of(w)) for w in W]
    # quotes more than 4c under the ask product were stale: 3 of 4 were cancelled or errored
    res["outliers_dropped"] = sum(r < -.04 for r in resid_ask)
    resid_pairs = [(prod_ask(legs_of(w)), r) for w, r in zip(W, resid_ask) if r >= -.04]
    res["by_ask_product"] = []
    for b, lab in enumerate(("< 97c", "97-98c", "98-99c", "99-99.5c", ">= 99.5c")):
        sel = [(p, r) for p, r in resid_pairs if pa_bucket(p) == b]
        if sel:
            res["by_ask_product"].append({"ask_product": lab, "windows": len(sel),
                                          "median_resid_c": round(100 * st.median(r for _, r in sel), 2),
                                          "share_quote_le_99c": pct(sum(p + r <= CAP for p, r in sel) / len(sel), 1)})
    resid_mid = [min(w["quotes"]) - w["fair"] for w in W]
    res["cheapest_minus_mid_fair_c"] = quantiles([100 * x for x in resid_mid])
    res["cheapest_minus_prod_ask_c"] = quantiles([100 * x for x in resid_ask])
    rows = []
    for lab, a, b in (("2-6 legs", 2, 7), ("7-10 legs", 7, 11), ("11+ legs", 11, 99)):
        sel = [w for w in W if a <= w["n_legs"] < b]
        if sel:
            rows.append({"legs": lab, "windows": len(sel),
                         "median_over_mid_c": round(100 * st.median(min(w["quotes"]) - w["fair"] for w in sel), 2),
                         "median_over_ask_c": round(100 * st.median(min(w["quotes"]) - prod_ask(legs_of(w)) for w in sel), 2),
                         "share_with_quote_le_99c": pct(sum(min(w["quotes"]) <= CAP for w in sel) / len(sel), 1)})
    res["by_legs"] = rows
    ex = [w for w in live if w["status"] == "executed"]
    acc = [w for w in live if w["status"] in ("executed", "cancelled", "error")]
    late = [w for w in acc if w["ts"] >= "2026-12-11 21:00"]  # after the quote-expiry fix
    res["fill_rate_after_acceptable_quote"] = pct(len(ex) / len(acc), 1) if acc else None
    res["fill_rate_after_fix"] = pct(sum(w["status"] == "executed" for w in late) / len(late), 1) if late else None
    rs = [ret(w["price"], w["combo_won"], w["stake"]) for w in ex]
    res["executed"] = len(ex)
    res["executed_won_at_settlement"] = sum(w["combo_won"] for w in ex)
    res["held_to_settlement_mean_ret"] = pct(st.mean(rs), 3)
    res["mean_fill_over_mid_c"] = round(100 * st.mean(w["price"] - w["fair"] for w in ex), 2)
    res["mean_fill_over_ask_c"] = round(100 * st.mean(w["price"] - prod_ask(legs_of(w)) for w in ex), 2)
    res["mean_fill_price"] = round(st.mean(w["price"] for w in ex), 4)
    res["mean_win_needed_to_break_even"] = round(st.mean(w["price"] * (1 + fee(w["stake"], w["price"]) / w["stake"]) for w in ex), 4)
    res["cash_outs"] = sum(1 for w in ex if (w.get("exit") or {}).get("exit") == "cashed_out")
    res["fees_pct_of_stake"] = round(100 * st.mean(fee(w["stake"], w["price"]) / w["stake"] for w in ex), 3)
    return res, resid_pairs


def legs_of(w):
    return [{"ask": l["ask"] if l["ask"] else 1.0} for l in w["legs"]]


def study_exec(recs, live):
    live_res, resid = live_side(live)
    fill = live_res["fill_rate_after_fix"] / 100 if live_res["fill_rate_after_fix"] else 1.0
    res = {"live": live_res, "fill_rate_used": fill, "models": []}
    for rname in ("old", "live", "97"):
        for model in ("mid+1.35c", "mid+3c", "ask", "ask+median", "ask+live"):
            f = fill if model == "ask+live" else 1.0
            row = {"rule": rname, "model": model + (f" x fill {fill:.0%}" if f < 1 else "")}
            for s in (None, "first60", "last40"):
                row[s or "all"] = run_combos(recs, RULES[rname], model, resid, fill=f, split=s)
            res["models"].append(row)
    # where is the edge? win rate vs average price paid, by price bucket (old rule, ask model)
    cal = defaultdict(lambda: [0, 0, 0.0])
    for r in recs:
        legs = r["legs"]
        if len(legs) < 2:
            continue
        q = prod_ask(legs)
        if q > CAP:
            continue
        b = min(9, int((q - .9) * 100)) if q >= .9 else -1
        cal[b][0] += 1
        cal[b][1] += all(l["won"] for l in legs)
        cal[b][2] += q
    res["calibration_ask_model_old"] = [{"price": "< 90c" if b < 0 else f"{90 + b}-{91 + b}c", "combos": n,
                                         "win_rate": pct(w / n, 2), "avg_price": pct(s / n, 2),
                                         "edge_pts": round(100 * (w - s) / n, 2)}
                                        for b, (n, w, s) in sorted(cal.items())]
    # validation: windows the live bot traded that are also in the database (Dec 10-13)
    byts = {r["close_ts"]: r for r in recs}
    v = []
    for w in live:
        t = datetime.strptime(w["ts"], "%Y-%m-%d %H:%M:%S")
        # bot logs in UTC on the VM; entry is 60 s before close
        close = int(t.replace(tzinfo=timezone.utc).timestamp()) // 60 * 60 + 60
        r = byts.get(close)
        if r and len(r["legs"]) >= 2 and w["quotes"]:
            v.append((prod_ask(r["legs"]), min(w["quotes"]), w["fair"], fair_mid(r["legs"])))
    if v:
        res["validation"] = {"windows": len(v),
                             "median_live_quote_minus_hist_prod_ask_c": round(100 * st.median(b - a for a, b, _, _ in v), 2),
                             "median_live_fair_minus_hist_fair_c": round(100 * st.median(c - d for _, _, c, d in v), 2),
                             "hist_predicts_bettable": sum(a + resid_median(resid) <= CAP for a, _, _, _ in v),
                             "live_bettable": sum(b <= CAP for _, b, _, _ in v)}
    return res, resid


# --- main ----------------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/studies")
    ap.add_argument("--live", default="out/studies/live_windows.json")
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    con = db.connect()
    spot = Spot()
    recs, check = build(con, spot)
    live = json.load(open(a.live))
    res = {"windows": len(recs), "combos": sum(r["kind"] == "COMBO" for r in recs),
           "days": len({r["close_ts"] // 86400 for r in recs}),
           "spot_vs_settlement_agreement": [check[1], check[0]]}
    res["execution"], resid = study_exec(recs, live)
    res["strike_distance"] = study_strike(recs, resid)
    res["time_of_day"] = study_time(recs, resid)
    res["volatility"] = study_vol(recs, resid)
    res["combos_vs_singles"] = study_singles(recs, resid)
    json.dump(res, open(os.path.join(a.out, "results.json"), "w"), indent=1, default=str)
    print(json.dumps(res, indent=1, default=str)[:200000])


if __name__ == "__main__":
    main()
