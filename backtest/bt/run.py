"""
Run the full backtest and write out/report.html plus CSVs.

  python -m bt.run                 # everything in the database
  python -m bt.run --days 7        # only the most recent 7 days
  python -m bt.run --bootstrap 50  # fewer resamples (faster)
"""
import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime

from . import analysis, db, live_check, report
from .botlink import C
from .execution import CENTRAL
from .portfolio import Sizing, run
from .strategy import collections_from_db, load_windows

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "out")

ASSUMPTIONS = [
    "Leg selection, combo matching and fair prices call the live bot's own functions (kalshi-bot/bot.py) with its "
    "config.py defaults: MIN_PROB 0.98, mid-price basis, EXIT_BELOW 0.90, MAX_COMBO_PREMIUM 3¢, single-leg fallback on.",
    "Entry quotes = the last 1-minute candle ending at or before :14:00; nothing after the entry time is used for "
    "selection. NO-side quotes use Kalshi's book identity (NO bid = 1 − YES ask).",
    "Combo membership: today's collection list is applied to all history (all 21 series are members, none YES-only, "
    "no size limit). Kalshi only lists member events for current windows.",
    "Combo quotes have no public history: price = fair + premium, shown from −1¢ to +3¢; quote availability is "
    "a random draw per window with a fixed seed (identical across sizing strategies).",
    "Combo buys and cash-out sales pay Kalshi's fee formula 0.07 × P × (1 − P) per contract (matches the fee seen on "
    "live and demo fills); single-leg buys use the same formula.",
    "Cash-out trigger is judged from the final minute's 1-minute candle (lows, or the close in the stricter variant); "
    "the bot's 2-readings-1-second-apart check can't be replayed from minute data. Sale price = product of current "
    "leg values − haircut; full, partial and failed sales are all modelled.",
    "Single-leg fills are capped by the contracts traded in the minute before entry (a liquidity proxy) unless "
    "'full' fills are selected.",
    "Payouts arrive 0, 15, 30 or 60 minutes after the close; cash-out proceeds arrive at the close.",
    "Gaps (Thursday pauses, outages) are detected from the data, not hardcoded: windows with no markets are simply absent.",
    "The parameter sweep picks its configuration on calibration and validation data only; the test period is used once.",
    "Maker pricing caveat: on the live market so far, makers quoted 98–99¢ for 15–18-leg combos whose "
    "independence-based fair price was about 91%, and section 1 shows such long combos actually won about 97%. If makers "
    "price near the realized win rate instead of the 'fair' estimate, the premium-over-fair scenarios here are "
    "optimistic and the bot's +3¢ limit rejects most long combos (as it did live). Quote availability here is random; "
    "real makers may decline selectively (adverse selection).",
]


def write_csv(path, rows):
    if not rows:
        return
    keys = list(rows[0].keys())
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: (json.dumps(v) if isinstance(v, (dict, list, tuple)) else v) for k, v in r.items()})


def flatten(prefix, d):
    return {f"{prefix}{k}": v for k, v in d.items()}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=float, default=None, help="only the most recent N days")
    ap.add_argument("--bootstrap", type=int, default=200)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--db", default=db.DEFAULT_PATH)
    ap.add_argument("--hours", default=None,
                    help="only bet in these local entry hours, e.g. 22-8 (10 PM to 8 AM)")
    ap.add_argument("--tz", default="America/New_York", help="time zone for --hours")
    args = ap.parse_args(argv)
    t0 = time.time()
    con = db.connect(args.db)
    # only windows whose candles are fully downloaded (a download may be running)
    span = con.execute("SELECT MIN(close_ts) a, MAX(close_ts) b FROM windows_fetched").fetchone()
    if not span["b"]:
        print("no downloaded windows: run `make fetch` first")
        return 1
    fetched = {r[0] for r in con.execute("SELECT close_ts FROM windows_fetched")}
    start = span["b"] - int(args.days * 86400) if args.days else span["a"]
    # ...and whose markets have entry quotes (archive candles may still be downloading)
    def covered(w):
        return w.markets and w.close_ts in fetched and \
            sum(m.quote is not None for m in w.markets) >= 0.9 * len(w.markets)
    loaded = load_windows(con, start=start, end=span["b"])
    windows = [w for w in loaded if covered(w)]
    dropped = sum(1 for w in loaded if w.markets) - len(windows)
    if dropped:
        print(f"skipping {dropped} windows whose candles aren't downloaded yet")
    hours_label = None
    if args.hours:
        from zoneinfo import ZoneInfo
        a, b = (int(x) for x in args.hours.split("-"))
        tz = ZoneInfo(args.tz)
        def in_hours(w):
            h = datetime.fromtimestamp(w.entry_ts, tz).hour
            return (a <= h < b) if a < b else (h >= a or h < b)
        before = len(windows)
        windows = [w for w in windows if in_hours(w)]
        hours_label = f"entries {a:02d}:00–{b:02d}:00 {args.tz} only"
        print(f"hours filter: {hours_label}: {len(windows)} of {before} windows")
    colls = collections_from_db(con)
    print(f"{len(windows)} windows, {sum(len(w.markets) for w in windows)} markets "
          f"({(windows[-1].close_ts - windows[0].close_ts) / 86400:.1f} days)", flush=True)

    print("1/5 predictive accuracy", flush=True)
    pred = analysis.predictive(windows, colls)
    print("2/5 viability grid", flush=True)
    via = analysis.viability(windows, colls)
    print("3/5 bankroll survival", flush=True)
    surv = analysis.survival(windows, colls, bootstrap=args.bootstrap)
    print("4/5 parameter sweep", flush=True)
    sw = analysis.sweep(windows, colls)
    print("5/5 live comparison", flush=True)
    live = live_check.compare(con)

    res = {
        "meta": {"start": windows[0].close_ts, "end": windows[-1].close_ts, "windows": len(windows),
                 "markets": sum(len(w.markets) for w in windows),
                 "days": (windows[-1].close_ts - windows[0].close_ts) / 86400,
                 "generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "bootstrap": args.bootstrap,
                 "assumptions": ASSUMPTIONS, "filter": hours_label},
        "predictive": pred, "viability": via, "survival": surv, "sweep": sw, "live": live,
    }
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "report.html"), "w") as f:
        f.write(report.render(res))
    with open(os.path.join(args.out, "results.json"), "w") as f:
        json.dump(res, f, default=str, indent=1)
    write_csv(os.path.join(args.out, "legs_calibration.csv"),
              [dict(r, table=t) for t in ("legs_by_price", "legs_by_seller", "legs_by_series",
                                          "combos_by_fair", "combos_by_nlegs") for r in pred[t]])
    write_csv(os.path.join(args.out, "viability.csv"),
              [{"premium": r["premium"], "exit_mode": r["exit_mode"], **flatten("all_", r["all"]),
                **flatten("test_", r["test"])} for r in via["grid"]])
    write_csv(os.path.join(args.out, "survival.csv"), surv["rows"])
    write_csv(os.path.join(args.out, "ruin_bootstrap.csv"), surv["bootstrap"])
    write_csv(os.path.join(args.out, "sweep.csv"),
              [{"MIN_PROB": r["MIN_PROB"], "max_legs": r["max_legs"], "EXIT_BELOW": r["EXIT_BELOW"],
                **flatten("calib_", r["calibration"]), **flatten("valid_", r["validation"])} for r in sw["results"]])
    outs = analysis.outcomes_for(windows, colls, CENTRAL)
    r = run(windows, outs, Sizing("original"), 100, CENTRAL.delay_min, keep_trades=True)
    write_csv(os.path.join(args.out, "trades_original_central_100.csv"), r.trades)
    print(f"done in {time.time() - t0:.0f}s -> {os.path.abspath(os.path.join(args.out, 'report.html'))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
