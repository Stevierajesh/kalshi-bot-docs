"""Prospective (out-of-sample) validation of the combo pricing model (Dec 14).

The model in bt/studies.py says: the cheapest maker quote = product of the legs' asks + a
residual whose distribution depends on that product; a fill succeeds 94.3% of the time.
It was fitted on the live windows up to Dec 14, 15:30 UTC. This tool:

  freeze  writes the model, the pass/fail criteria and the cutoff time to a JSON file that is
          committed to git BEFORE any new data is looked at (pre-registration);
  check   parses a newer VM journal, keeps only windows after the cutoff, and tests them
          against the frozen file. Nothing is refitted.

The bot already logs, every window, each leg's ask and every quote it receives (even when it
doesn't buy), so the data collects itself. Pull the journal (04-cloud.md, "Pulling logs"), then:

    python -m bt.prospective check ../cloud-logs/<new>.txt prospective/model-frozen-20261214.json

Tests (all fixed in advance):
  T1 share of windows with a quote <= 99c, per ask-product bucket and overall (binomial)
  T2 quote minus ask product: median within +-0.5c of the frozen median; KS distance
  T3 fill rate after an acceptable quote (binomial, against 94.3%)
  T4 realized return per executed bet (held to settlement) vs the model's prediction for the
     same windows (reported, not a pass/fail test until 300+ bets: losses are too rare)
"""
import json
import math
import sys
from datetime import datetime, timezone

from . import live_econ
from . import studies as S

CUTOFF = "2026-12-14 15:30:38"  # last line of cloud-logs/kalshi-bot-20261214-1105.txt (UTC)
MIN_WINDOWS = 300               # T1 needs ~300 windows to tell 8% from 4% bettable (95% / 80% power)
BUCKETS = ("< 97c", "97-98c", "98-99c", "99-99.5c", ">= 99.5c")


def prod_ask_live(w):
    return math.prod((l["ask"] or 1.0) for l in w["legs"])


def freeze(live_json, out):
    live = json.load(open(live_json))
    res, pairs = S.live_side(live)
    by = {b: sorted(r for p, r in pairs if S.pa_bucket(p) == i) for i, b in enumerate(BUCKETS)}
    model = {
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data_cutoff_utc": CUTOFF,
        "fit_windows": len(pairs),
        "residuals_by_bucket": by,
        "fill_rate": res["fill_rate_after_fix"] / 100,
        "median_resid": S.resid_median(pairs),
        "criteria": {
            "T1": "overall share of windows with a quote <= 99c inside the 95% binomial interval of the model's "
                  "prediction for those same windows (each window predicted from its own ask product)",
            "T2": "median (quote - ask product) within +-0.5c of the frozen median; KS distance reported",
            "T3": "fill rate after an acceptable quote: 95% interval includes 94.3%, or is above it",
            "min_windows": MIN_WINDOWS,
        },
    }
    json.dump(model, open(out, "w"), indent=1)
    print(f"froze {len(pairs)} live windows into {out}")


def wilson(k, n):
    return S.wilson(k, n)


def ks(a, b):
    a, b = sorted(a), sorted(b)
    i = j = 0
    d = 0.0
    while i < len(a) and j < len(b):
        if a[i] <= b[j]:
            i += 1
        else:
            j += 1
        d = max(d, abs(i / len(a) - j / len(b)))
    n = len(a) * len(b) / (len(a) + len(b))
    p = 2 * sum((-1) ** (k - 1) * math.exp(-2 * k * k * n * d * d) for k in range(1, 50))
    return round(d, 3), round(min(1.0, max(0.0, p)), 4)


def check(log, frozen):
    M = json.load(open(frozen))
    wins = [w for w in live_econ.parse(log) if w["ts"] > M["data_cutoff_utc"]]
    res = live_econ.leg_results(wins)
    for w in wins:
        for l in w["legs"]:
            l["result"] = res.get(l["ticker"])
        w["combo_won"] = all(l["result"] == l["side"] for l in w["legs"]) if all(l["result"] for l in w["legs"]) else None
    W = [w for w in wins if w["quotes"]]
    out = {"cutoff": M["data_cutoff_utc"], "new_windows": len(wins), "with_quotes": len(W),
           "enough_data": len(W) >= M["criteria"]["min_windows"]}
    by = M["residuals_by_bucket"]
    # T1: predicted chance each window gets a quote <= 99c, from the frozen residuals of its bucket
    pred, obs, rows = 0.0, 0, {b: [0, 0.0, 0] for b in BUCKETS}
    for w in W:
        pa = prod_ask_live(w)
        b = BUCKETS[S.pa_bucket(pa)]
        v = by[b]
        p = sum(pa + r <= S.CAP + 1e-9 for r in v) / len(v) if v else 0.0
        o = min(w["quotes"]) <= S.CAP + 1e-9
        pred += p
        obs += o
        rows[b][0] += 1
        rows[b][1] += p
        rows[b][2] += o
    n = len(W)
    if n:
        out["T1"] = {"predicted": round(pred / n, 3), "observed": round(obs / n, 3),
                     "observed_95ci": [round(x, 3) for x in wilson(obs, n)],
                     "pass": bool(wilson(obs, n)[0] <= pred / n <= wilson(obs, n)[1]),
                     "by_bucket": {b: {"windows": r[0], "predicted": round(r[1] / r[0], 3) if r[0] else None,
                                       "observed": round(r[2] / r[0], 3) if r[0] else None} for b, r in rows.items()}}
        # T2
        resid = [min(w["quotes"]) - prod_ask_live(w) for w in W]
        resid = [r for r in resid if r >= -.04]
        frozen_all = [r for v in by.values() for r in v]
        med = sorted(resid)[len(resid) // 2] if resid else None
        out["T2"] = {"median_new_c": round(100 * med, 2) if resid else None, "median_frozen_c": round(100 * M["median_resid"], 2),
                     "pass": bool(resid and abs(med - M["median_resid"]) <= .005),
                     "ks_distance_and_p": ks(resid, frozen_all) if resid else None}
    # T3
    acc = [w for w in wins if w["status"] in ("executed", "cancelled", "error")]
    if acc:
        k = sum(w["status"] == "executed" for w in acc)
        lo, hi = wilson(k, len(acc))
        out["T3"] = {"attempts": len(acc), "filled": k, "rate": round(k / len(acc), 3), "ci95": [round(lo, 3), round(hi, 3)],
                     "pass": bool(hi >= M["fill_rate"])}
    # T4 (reported only)
    ex = [w for w in wins if w["status"] == "executed" and w["combo_won"] is not None and w.get("price")]
    if ex:
        real = [S.ret(w["price"], w["combo_won"], w["stake"]) for w in ex]
        out["T4"] = {"bets": len(ex), "won": sum(w["combo_won"] for w in ex),
                     "realized_mean_ret_pct": round(100 * sum(real) / len(real), 3),
                     "note": "not a pass/fail test below ~300 bets"}
    print(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        freeze(sys.argv[2], sys.argv[3])
    else:
        check(sys.argv[2], sys.argv[3])
