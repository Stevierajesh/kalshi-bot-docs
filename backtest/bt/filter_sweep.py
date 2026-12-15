"""Shaky-leg filter cutoff sweep (Dec 14).

For MIN_PROB 0.99 with legs at 99.9%+ exempt, drop legs whose lowest mid in the minute
before entry was below each cutoff; report bets, losses, bets per loss at 1.35c / 3c / 5c
premium, an older-60% / newer-40% split, and per-day returns (all-in compounding).

    python -m bt.filter_sweep out/filter_sweep.json
"""
import json, sys
import statistics as st
from collections import defaultdict
from . import loss_study as L
from . import db
from .strategy import collections_from_db, plan_window
con = db.connect(); colls = collections_from_db(con)
windows, pre = L.load(con)
combos = []
for w in windows:
    plan = plan_window(w, colls)
    if plan.kind != "COMBO": continue
    idx = {m.ticker: m for m in w.markets}; feats = []
    for leg in plan.legs:
        m = idx[leg.market_ticker]
        if m.result not in ("yes", "no"): feats = None; break
        feats.append(L.leg_features(leg, m, pre.get(m.ticker, [])))
    if feats: combos.append((w.close_ts, feats))
days = len({c // 86400 for c, _ in combos})
def rule(mp, cut, exempt=.999):
    return lambda legs: [l for l in legs if l["p"] >= mp and (l["p"] >= exempt or cut is None or l["low1"] is None or l["low1"] >= cut)]
def run(r, prem):
    bets=wins=0; tot=0.0
    for _, legs in combos:
        k = r(legs)
        if not k or len(k) < 2: continue
        fair = 1.0
        for l in k: fair *= l["p"]
        won = all(l["won"] for l in k)
        x = L.combo_ev(fair, won, prem)
        if x is None: continue
        bets += 1; wins += won; tot += x
    return bets, bets-wins, tot
out = {"days": days, "windows": len(combos), "rows": []}
cases = [("0.98 no filter (old)", .98, None), ("0.99 no filter", .99, None)] + [(f"0.99 drop <{c:.0%}", .99, c) for c in (.5,.7,.8,.85,.9,.93,.95,.97,.98)]
for name, mp, cut in cases:
    row = {"case": name}
    for prem in (.0135, .03, .05):
        b, lo, tot = run(rule(mp, cut), prem)
        row[str(prem)] = {"bets": b, "losses": lo, "per_loss": round(b/lo) if lo else None, "ev_bet": tot/b if b else 0, "per_day": tot/days}
    out["rows"].append(row)
json.dump(out, open(sys.argv[1], "w"), indent=1)
print("days", days, "windows", len(combos))
print(f"{'case':<22}" + "".join(f"| {'prem '+p:^34}" for p in ("1.35c","3c","5c")))
for r in out["rows"]:
    s = f"{r['case']:<22}"
    for p in (".0135",".03",".05"):
        x = r[str(float(p))]
        s += f"| {x['bets']:5d} b {x['losses']:3d} L 1/{str(x['per_loss']):>5} {x['per_day']*100:+6.2f}%/d "
    print(s)
dd = sorted({c // 86400 for c, _ in combos}); cut_ts = dd[int(len(dd)*.6)]*86400
A=[c for c in combos if c[0]<cut_ts]; B=[c for c in combos if c[0]>=cut_ts]
print("\nsplit check @3c (older 60% | newer 40%): bets/losses")
for name, mp, cut in cases:
    res=[]
    for part in (A,B):
        bets=lo=0
        for _, legs in part:
            k=rule(mp,cut)(legs)
            if not k or len(k)<2: continue
            fair=1.0
            for l in k: fair*=l["p"]
            if L.combo_ev(fair, True, .03) is None: continue
            bets+=1; lo+= not all(l["won"] for l in k)
        res.append(f"{bets:5d}/{lo:3d}")
    print(f"{name:<22} {res[0]} | {res[1]}")

from collections import defaultdict
for prem in (.03,.05):
  for cut in (.97,.98):
    byday=defaultdict(list)
    for ts, legs in combos:
        k=rule(.99,cut)(legs)
        if not k or len(k)<2: continue
        fair=1.0
        for l in k: fair*=l["p"]
        won=all(l["won"] for l in k)
        r=L.combo_ev(fair,won,prem)
        if r is None: continue
        byday[ts//86400].append(r)
    alldays=sorted({c//86400 for c,_ in combos})
    dr=[]; lossdays=0; nb=[]
    for d in alldays:
        g=1.0
        for r in byday.get(d,[]): g*=1+r
        dr.append(g-1); nb.append(len(byday.get(d,[])))
        lossdays+= any(r<-0.5 for r in byday.get(d,[]))
    good=[x for x in dr if x>-0.5]
    print(f"cut {cut} prem {prem*100:.0f}c: bets/day med {st.median(nb)}  day return median {st.median(dr)*100:+.1f}%  good-day mean {st.mean(good)*100:+.1f}%  days with a loss {lossdays}/{len(dr)}")
