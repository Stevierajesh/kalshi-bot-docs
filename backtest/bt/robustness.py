"""Uncertainty and bankroll survival under the real-price model (Dec 14).

Study 2, uncertainty with correlated outcomes:
  - how correlated the outcomes are: legs failing together inside a combo, losses clustering
    across windows and days (index of dispersion), daily return autocorrelation;
  - nested bootstrap: resample DAYS of history (keeps every within-day correlation) and, at the
    same time, the LIVE WINDOWS the price model is built from, plus the fill rate (Beta). Gives
    confidence intervals for EV per bet and per day, and the chance the edge is <= 0. Compared
    with the naive interval that treats bets as independent.
Study 3, drawdown and bankroll survival:
  - Monte Carlo paths of 90 days built from resampled historical days, with the bot's sizing
    (100% below $45.20, 50% above, $100 cap) and alternatives; price-model uncertainty is
    included by giving each path its own resampled set of live quotes;
  - adverse scenarios: worse quotes, more losses, fewer fills, weekday-only and recent-only
    regimes, and all of them together.

    python -m bt.robustness --out out/robustness
"""
import argparse
import bisect
import json
import math
import os
import random
import statistics as st
from collections import defaultdict
from datetime import datetime, timezone

from . import db
from . import studies as S

RNG = random.Random(11)


def candidates(recs, rule):
    """Per window with 2+ legs: (day, close_ts, ask product, won, weekday?)."""
    out = []
    for r in recs:
        legs = rule(r["legs"])
        if len(legs) < 2:
            continue
        out.append((r["close_ts"] // 86400, r["close_ts"], S.prod_ask(legs), all(l["won"] for l in legs),
                    S.period_of(r["close_ts"])[1] == "weekday"))
    return out


def resid_sets(live_resid, n, shift=0.0):
    """n resampled versions of the live residual table, as sorted lists per ask-product bucket."""
    out = []
    for k in range(n):
        smp = live_resid if k == 0 else [RNG.choice(live_resid) for _ in live_resid]
        b = defaultdict(list)
        for pa, r in smp:
            b[S.pa_bucket(pa)].append(r + shift)
        out.append({k2: sorted(v) for k2, v in b.items()})
    return out


# --- study 2 -----------------------------------------------------------------------------
def correlation(recs, cands_old):
    # legs failing together vs independence (per-leg fail rate by entry-chance band)
    band = lambda p: 0 if p < .99 else 1 if p < .999 else 2
    n = defaultdict(lambda: [0, 0])
    for r in recs:
        for l in r["legs"]:
            n[band(l["p"])][0] += 1
            n[band(l["p"])][1] += not l["won"]
    fr = {k: v[1] / v[0] for k, v in n.items()}
    obs2 = exp2 = 0.0
    for r in recs:
        if len(r["legs"]) < 2:
            continue
        ps = [fr[band(l["p"])] for l in r["legs"]]
        p0 = math.prod(1 - p for p in ps)
        p1 = sum(p * p0 / (1 - p) for p in ps)
        exp2 += 1 - p0 - p1
        obs2 += sum(not l["won"] for l in r["legs"]) >= 2
    # losses clustering across consecutive windows and days (old leg set: enough losses)
    seq = sorted(cands_old, key=lambda c: c[1])
    base = sum(not c[3] for c in seq) / len(seq)
    after = [not b[3] for a, b in zip(seq, seq[1:]) if not a[3] and b[1] - a[1] == 900]
    byday = defaultdict(int)
    days = sorted({c[0] for c in seq})
    for c in seq:
        byday[c[0]] += not c[3]
    counts = [byday[d] for d in days]
    m = st.mean(counts)
    return {"combos_with_2plus_failed_legs": int(obs2), "expected_if_independent": round(exp2, 1),
            "old_loss_rate": round(100 * base, 2),
            "old_loss_rate_right_after_a_loss": round(100 * sum(after) / len(after), 2) if after else None,
            "pairs_after_a_loss": len(after),
            "losses_per_day_mean": round(m, 2), "losses_per_day_variance": round(st.pvariance(counts), 2),
            "index_of_dispersion": round(st.pvariance(counts) / m, 2) if m else None,
            "max_losses_in_a_day": max(counts)}


def day_matrix(cands, rset, stake=20.0):
    """Per day and per live residual index j: bets, losses, return sums if every window used residual j.
    Returned as {day: {(bucket, j): [bets, losses, ret]}}."""
    M = defaultdict(lambda: defaultdict(lambda: [0, 0, 0.0]))
    for d, _, pa, won, _ in cands:
        b = S.pa_bucket(pa)
        for j, r in enumerate(rset.get(b, [])):
            q = pa + r
            if q > S.CAP + 1e-9:
                break  # sorted: the rest are dearer
            x = S.ret(max(q, .01), won, stake)
            e = M[d][(b, j)]
            e[0] += 1
            e[1] += not won
            e[2] += x
    return M


def boot_uncertainty(cands, live_pairs, fills, B=500, block=1, modes=("price+days", "days_only", "price_only")):
    """Nested bootstrap over days (blocks of `block` days), live windows and fill rate."""
    base = resid_sets(live_pairs, 1)[0]
    M = day_matrix(cands, base)
    days = sorted({c[0] for c in cands})
    blocks = [days[i:i + block] for i in range(0, len(days), block)]
    # map each live pair to its (bucket, j) in the sorted base table, so a resample = weights per (bucket, j)
    idx_of = []
    seen = defaultdict(int)
    for pa, r in live_pairs:
        b = S.pa_bucket(pa)
        v = base[b]
        k = bisect.bisect_left(v, r) + seen[(b, r)]
        seen[(b, r)] += 1
        idx_of.append((b, k))
    ex, fail = fills
    out = {m: [] for m in modes}
    for mode in out:
        for _ in range(B):
            if mode == "days_only":
                w = {bj: 1.0 for bj in idx_of}
            else:
                w = defaultdict(float)
                for _ in idx_of:
                    w[RNG.choice(idx_of)] += 1
            tot = defaultdict(float)
            for (b, j), c in w.items():
                tot[b] += c
            wn = {(b, j): c / tot[b] for (b, j), c in w.items()}
            f = RNG.betavariate(ex + 1, fail + 1) if mode != "days_only" else ex / (ex + fail)
            pick = blocks if mode == "price_only" else [RNG.choice(blocks) for _ in blocks]
            bets = loss = ev = 0.0
            nd = 0
            for blk in pick:
                for d in blk:
                    nd += 1
                    for bj, e in M.get(d, {}).items():
                        x = wn.get(bj)
                        if x:
                            bets += x * e[0]
                            loss += x * e[1]
                            ev += x * e[2]
            out[mode].append((ev / bets if bets else 0, f * ev / nd, bets / loss if loss else float("inf"), f * bets / nd))
    res = {}
    for mode, v in out.items():
        evb = sorted(x[0] for x in v)
        evd = sorted(x[1] for x in v)
        bpl = sorted(x[2] for x in v)
        bpd = sorted(x[3] for x in v)
        q = lambda a, p: a[min(len(a) - 1, int(p * len(a)))]
        res[mode] = {"ev_per_bet_pct": [round(100 * q(evb, .025), 2), round(100 * q(evb, .5), 2), round(100 * q(evb, .975), 2)],
                     "ev_per_day_pct_of_stake": [round(100 * q(evd, .025), 1), round(100 * q(evd, .5), 1), round(100 * q(evd, .975), 1)],
                     "bets_per_day": [round(q(bpd, .025), 1), round(q(bpd, .5), 1), round(q(bpd, .975), 1)],
                     "bets_per_loss": [round(q(bpl, .025)), round(q(bpl, .5)), None if q(bpl, .975) == float("inf") else round(q(bpl, .975))],
                     "chance_ev_le_0": round(sum(x[0] <= 0 for x in v) / len(v), 3)}
    return res


def naive_ci(cands, live_pairs):
    """Treat every bet as independent: EV per bet +- 1.96 SE (expected over residuals)."""
    base = resid_sets(live_pairs, 1)[0]
    xs, ws = [], []
    for d, _, pa, won, _ in cands:
        rs = base.get(S.pa_bucket(pa), [])
        for r in rs:
            q = pa + r
            if q > S.CAP + 1e-9:
                break
            xs.append(S.ret(max(q, .01), won))
            ws.append(1 / len(rs))
    W = sum(ws)
    m = sum(w * x for w, x in zip(ws, xs)) / W
    sd = math.sqrt(sum(w * (x - m) ** 2 for w, x in zip(ws, xs)) / W)
    se = sd / math.sqrt(W)
    return {"bets": round(W), "ev_per_bet_pct": [round(100 * (m - 1.96 * se), 2), round(100 * m, 2), round(100 * (m + 1.96 * se), 2)]}


# --- study 3 -----------------------------------------------------------------------------
def tiers_live(bal):
    return min(bal * (0.5 if bal >= 45.20 else 1.0), 100.0)


SIZINGS = {"live: 100% below $45.20, 50% above, $100 cap": tiers_live,
           "50%, $100 cap": lambda b: min(.5 * b, 100.0),
           "25%, $100 cap": lambda b: min(.25 * b, 100.0),
           "10%, $100 cap": lambda b: min(.1 * b, 100.0)}


def prep_days(cands, rsets):
    """Per residual set: {day: [(close_ts, sorted acceptable residuals, n in bucket, pa, won)]} for windows
    that can be bet at all; plus the weekday flag per day."""
    out = []
    for rs in rsets:
        D = defaultdict(list)
        for d, ts, pa, won, wk in cands:
            v = rs.get(S.pa_bucket(pa), [])
            k = bisect.bisect_right(v, S.CAP - pa + 1e-9)
            if k:
                D[d].append((ts, v[:k], len(v), pa, won))
        for d in D:
            D[d].sort()
        out.append(D)
    return out


def simulate(cands, prepped, sizing, start, days_pool, horizon=90, n=1000, fill=.943, extra_loss=0.0, snap=(30, 90)):
    finals = {h: [] for h in snap}
    ruin = {h: 0 for h in snap}
    dd50 = {h: 0 for h in snap}
    mdds = []
    below = {h: 0 for h in snap}
    for _ in range(n):
        D = RNG.choice(prepped)
        bal, peak, mdd, dead = start, start, 0.0, False
        for t in range(1, horizon + 1):
            if not dead:
                for ts, acc, nb, pa, won in D.get(RNG.choice(days_pool), ()):
                    if RNG.random() >= len(acc) / nb or RNG.random() >= fill:
                        continue
                    stake = sizing(bal)
                    if stake < 1.0:
                        dead = True
                        break
                    q = max(pa + RNG.choice(acc), .01)
                    w = won and not (extra_loss and RNG.random() < extra_loss)
                    bal += stake * S.ret(q, w, stake)
                    peak = max(peak, bal)
                    mdd = max(mdd, 1 - bal / peak)
                if sizing(bal) < 1.0:
                    dead = True
            if t in finals:
                finals[t].append(bal)
                ruin[t] += dead
                dd50[t] += mdd >= .5
                below[t] += bal < start
        mdds.append(mdd)
    res = {}
    for h in snap:
        f = sorted(finals[h])
        q = lambda p: f[min(len(f) - 1, int(p * len(f)))]
        res[f"day{h}"] = {"ruin": round(ruin[h] / n, 3), "drawdown_50pct_or_more": round(dd50[h] / n, 3),
                          "below_start": round(below[h] / n, 3), "p5": round(q(.05), 2), "median": round(q(.5), 2),
                          "p95": round(q(.95), 2)}
    m = sorted(mdds)
    res["max_drawdown_median_pct"] = round(100 * m[len(m) // 2], 1)
    res["max_drawdown_p90_pct"] = round(100 * m[int(.9 * len(m))], 1)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/robustness")
    ap.add_argument("--live", default="out/studies/live_windows.json")
    ap.add_argument("--paths", type=int, default=1000)
    ap.add_argument("--boot", type=int, default=500)
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    con = db.connect()
    recs, _ = S.build(con, S.Spot())
    live = json.load(open(a.live))
    _, live_pairs = S.live_side(live)
    acc = [w for w in live if w["status"] in ("executed", "cancelled", "error") and w["ts"] >= "2026-12-11 21:00"]
    fills = (sum(w["status"] == "executed" for w in acc), sum(w["status"] != "executed" for w in acc))
    cands = {k: candidates(recs, S.RULES[k]) for k in ("old", "live", "97")}
    res = {"fills_after_fix": fills, "correlation": correlation(recs, cands["old"]), "uncertainty": {}, "survival": {}}

    # in-sample check: the price model uses Dec 10-14 quotes; drop Dec 10-13 from history
    dec10 = int(datetime(2026, 12, 10, tzinfo=timezone.utc).timestamp()) // 86400
    for k in ("old", "live", "97"):
        u = boot_uncertainty(cands[k], live_pairs, fills, B=a.boot)
        u_week = boot_uncertainty(cands[k], live_pairs, fills, B=a.boot, block=7, modes=("price+days",))
        res["uncertainty"][k] = {"day_blocks": u, "week_blocks": u_week["price+days"], "naive_iid": naive_ci(cands[k], live_pairs),
                                 "without_dec10_13": naive_ci([c for c in cands[k] if c[0] < dec10], live_pairs)}
        print(k, json.dumps(res["uncertainty"][k]), flush=True)

    days_all = sorted({c[0] for c in cands["live"]})
    wk_days = sorted({c[0] for c in cands["live"] if c[4]})
    recent = days_all[int(.6 * len(days_all)):]
    scen = {"base": dict(shift=0.0, extra=0.0, fill=.943, pool=days_all),
            "quotes 0.5c dearer": dict(shift=.005, extra=0.0, fill=.943, pool=days_all),
            "twice the losses": dict(shift=0.0, extra=1 / 421, fill=.943, pool=days_all),
            "four times the losses": dict(shift=0.0, extra=3 / 421, fill=.943, pool=days_all),
            "fills 80%": dict(shift=0.0, extra=0.0, fill=.80, pool=days_all),
            "weekdays only": dict(shift=0.0, extra=0.0, fill=.943, pool=wk_days),
            "newest 40% of days only": dict(shift=0.0, extra=0.0, fill=.943, pool=recent),
            "all adverse together (0.5c, 2x losses, 80% fills, newest days)": dict(shift=.005, extra=1 / 421, fill=.80, pool=recent)}
    for rule in ("live", "97"):
        res["survival"][rule] = {}
        for sname, sc in scen.items():
            rsets = resid_sets(live_pairs, 40, sc["shift"])
            prepped = prep_days(cands[rule], rsets)
            res["survival"][rule][sname] = {}
            for start in (12.06, 100.0):
                for zname, z in SIZINGS.items():
                    if sname != "base" and not zname.startswith(("live", "25%")):
                        continue
                    r = simulate(cands[rule], prepped, z, start, sc["pool"], n=a.paths, fill=sc["fill"], extra_loss=sc["extra"])
                    res["survival"][rule][sname][f"${start:g} | {zname}"] = r
                    print(rule, sname, start, zname, json.dumps(r), flush=True)
    json.dump(res, open(os.path.join(a.out, "results.json"), "w"), indent=1, default=str)


if __name__ == "__main__":
    main()
