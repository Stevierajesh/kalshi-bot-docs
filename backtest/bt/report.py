"""Render the results as one standalone HTML page (out/report.html)."""
import html
import math
from datetime import datetime, timezone

from .execution import CENTRAL, OPTIMISTIC, PESSIMISTIC
from .portfolio import LABELS, STRATEGIES

CSS = """
:root{--bg:#0e1117;--panel:#151a23;--panel2:#1b2230;--border:#262f3d;--text:#dbe1ec;--muted:#838ea1;
--dim:#5d6675;--green:#43c08a;--red:#e8635f;--accent:#63a4e0;--amber:#e0ae4a;
--mono:"SF Mono","Cascadia Code","JetBrains Mono",Consolas,monospace;--sans:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.55 var(--sans)}
main{max-width:1200px;margin:0 auto;padding:24px 24px 60px}h1{font:600 20px var(--mono);margin:0 0 4px}
h2{font:600 15px var(--sans);margin:32px 0 6px;padding-top:12px;border-top:1px solid var(--border)}
h3{font:600 13px var(--sans);margin:20px 0 6px;color:var(--muted);text-transform:uppercase;letter-spacing:.6px}
p{margin:6px 0 10px;color:var(--muted)}.sub{color:var(--dim);font-size:13px}
.tag{display:inline-block;font:600 11px var(--mono);padding:3px 7px;border-radius:4px;margin-right:6px}
.hist{background:rgba(67,192,138,.15);color:var(--green)}.model{background:rgba(224,174,74,.15);color:var(--amber)}
table{border-collapse:collapse;width:100%;font-size:13px;margin:6px 0 12px;background:var(--panel);border:1px solid var(--border);border-radius:8px;overflow:hidden}
th{text-align:left;font-weight:500;color:var(--muted);font-size:11px;text-transform:uppercase;letter-spacing:.4px;padding:7px 9px;border-bottom:1px solid var(--border);background:var(--panel2)}
td{padding:6px 9px;border-bottom:1px solid var(--border)}tr:last-child td{border-bottom:none}
td.n{text-align:right;font-family:var(--mono);font-variant-numeric:tabular-nums}.pos{color:var(--green)}.neg{color:var(--red)}.warn{color:var(--amber)}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px;margin:14px 0}
.card{background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:12px 14px}
.card .l{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.5px}.card .v{font:600 19px var(--mono);margin-top:4px}
.card .s{font-size:12px;color:var(--dim)}ul{color:var(--muted);margin:4px 0 10px}li{margin:3px 0}
svg text{fill:var(--dim);font:11px var(--mono)}.box{background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:12px}
"""
COLORS = {"original": "#e8635f", "percent": "#e0ae4a", "cap": "#63a4e0", "cap_protect": "#43c08a",
          "tiered": "#b39ddb"}


def e(x):
    return html.escape(str(x))


def pct(x, d=1, sign=False):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    s = f"{x * 100:+.{d}f}%" if sign else f"{x * 100:.{d}f}%"
    return s


def money(x):
    return "—" if x is None else f"${x:,.2f}"


def cls(x):
    return "" if x is None else ("pos" if x > 0 else "neg" if x < 0 else "")


def day(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%b %d, %Y %H:%M UTC")


def table(headers, rows, num_from=1):
    h = "".join(f"<th>{e(x)}</th>" for x in headers)
    body = ""
    for r in rows:
        body += "<tr>" + "".join(
            f'<td class="{"n " if i >= num_from else ""}{c[1] if isinstance(c, tuple) else ""}">'
            f'{c[0] if isinstance(c, tuple) else c}</td>' for i, c in enumerate(r)) + "</tr>"
    return f"<table><tr>{h}</tr>{body}</table>"


def calib_rows(rows):
    out = []
    for r in rows:
        sig = "yes" if r["significant"] else "no"
        out.append([e(r["group"]), r["n"], pct(r["implied"], 2), pct(r["actual"], 2),
                    f'{pct(r["ci_low"], 1)} – {pct(r["ci_high"], 1)}',
                    (pct(r["edge"], 2, True), cls(r["edge"])), sig])
    return out


def calib_svg(rows, w=560, h=260):
    pts = [r for r in rows if r["n"] >= 20]
    if not pts:
        return ""
    lo = min(min(r["implied"], r["ci_low"]) for r in pts) - 0.005
    lo = max(0.0, min(lo, 0.9))
    x = lambda v: 50 + (v - lo) / (1 - lo) * (w - 70)
    y = lambda v: h - 30 - (v - lo) / (1 - lo) * (h - 50)
    s = f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
    s += f'<line x1="{x(lo)}" y1="{y(lo)}" x2="{x(1)}" y2="{y(1)}" stroke="#333e50" stroke-dasharray="4"/>'
    for t in (lo, (lo + 1) / 2, 1):
        s += f'<text x="{x(t)}" y="{h - 10}" text-anchor="middle">{t * 100:.1f}%</text>'
        s += f'<text x="44" y="{y(t) + 4}" text-anchor="end">{t * 100:.1f}%</text>'
    for r in pts:
        cx = x(r["implied"])
        s += f'<line x1="{cx}" x2="{cx}" y1="{y(r["ci_low"])}" y2="{y(r["ci_high"])}" stroke="#63a4e0"/>'
        s += (f'<circle cx="{cx}" cy="{y(r["actual"])}" r="4" fill="#63a4e0"><title>{e(r["group"])}: '
              f'implied {pct(r["implied"], 2)}, actual {pct(r["actual"], 2)} (n={r["n"]})</title></circle>')
    s += f'<text x="{w - 20}" y="{y(1) + 14}" text-anchor="end">dashed = perfectly calibrated</text></svg>'
    return s


def curves_svg(curves, start, w=1000, h=260):
    if not curves:
        return ""
    allv = [v for c in curves.values() for _, v in c] + [start]
    t0 = min(c[0][0] for c in curves.values() if c)
    t1 = max(c[-1][0] for c in curves.values() if c)
    lo, hi = 0.0, max(allv) * 1.05 or 1
    log = hi / max(start, 1) > 20
    f = (lambda v: math.log10(max(v, 0.1))) if log else (lambda v: v)
    flo, fhi = (f(0.1), f(hi)) if log else (lo, hi)
    x = lambda t: 60 + (t - t0) / max(t1 - t0, 1) * (w - 80)
    y = lambda v: h - 25 - (f(v) - flo) / max(fhi - flo, 1e-9) * (h - 45)
    s = f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
    for v in (start, hi / 2 if not log else start * 10, hi):
        s += f'<line x1="60" x2="{w - 20}" y1="{y(v)}" y2="{y(v)}" stroke="#262f3d"/>'
        s += f'<text x="54" y="{y(v) + 4}" text-anchor="end">${v:,.0f}</text>'
    for k, c in curves.items():
        d = "M" + "L".join(f"{x(t):.1f},{y(v):.1f}" for t, v in c)
        s += f'<path d="{d}" fill="none" stroke="{COLORS[k]}" stroke-width="1.8"><title>{LABELS[k]}</title></path>'
    s += f'<text x="60" y="{h - 6}">{day(t0)[:12]}</text><text x="{w - 20}" y="{h - 6}" text-anchor="end">{day(t1)[:12]}</text>'
    s += "</svg>" + "".join(f'<span class="tag" style="color:{COLORS[k]}">— {LABELS[k]}</span>' for k in curves)
    return s + (' <span class="sub">(log scale)</span>' if log else "")


def render(res):
    meta, pred, via, surv, sw, live = (res[k] for k in ("meta", "predictive", "viability", "survival", "sweep", "live"))
    out = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Kalshi bot backtest</title><style>{CSS}</style></head><body><main>"]
    out.append(f"<h1>Kalshi 15-minute combo bot: historical backtest</h1>"
               f"<p class='sub'>{day(meta['start'])} → {day(meta['end'])} · {meta['windows']:,} windows · "
               f"{meta['markets']:,} markets · {meta['days']:.1f} days · generated {meta['generated']}</p>")
    if meta.get("filter"):
        out.append(f"<p class='warn'><b>Time filter:</b> {e(meta['filter'])}. Only windows whose :14 entry falls in "
                   "these hours are bet on or counted; payouts that arrive later still return to the bankroll.</p>")
    out.append("<p><span class='tag hist'>HISTORICAL</span>uses only real prices and results. "
               "<span class='tag model'>MODEL</span>depends on execution assumptions (combo prices, cash-outs, fills, payout delays) "
               "that Kalshi publishes no history for, so they are shown across a range of values.</p>")

    # ---- headline cards
    hi = [r for r in pred["legs_by_price"] if r["group"].startswith(("0.980", "0.990", "0.995"))]
    n98 = sum(r["n"] for r in hi)
    act98 = sum(r["actual"] * r["n"] for r in hi) / n98 if n98 else None
    imp98 = sum(r["implied"] * r["n"] for r in hi) / n98 if n98 else None
    cb = pred["combos"]
    central = next(r for r in via["grid"] if r["premium"] == CENTRAL.premium and r["exit_mode"] == CENTRAL.exit_mode)["all"]
    s100 = {r["strategy"]: r for r in surv["rows"] if r["scenario"] == "central" and r["delay"] == 30 and r["start"] == 100}
    out.append("<div class='cards'>")
    out.append(f"<div class='card'><div class='l'>Legs ≥98%: actual vs implied</div><div class='v {cls((act98 or 0) - (imp98 or 0))}'>"
               f"{pct(act98, 2)} vs {pct(imp98, 2)}</div><div class='s'>{n98:,} legs · historical</div></div>")
    out.append(f"<div class='card'><div class='l'>Combos: actual vs implied win rate</div><div class='v {cls((cb['actual'] or 0) - (cb['implied'] or 0))}'>"
               f"{pct(cb['actual'], 1)} vs {pct(cb['implied'], 1)}</div><div class='s'>{cb['n']:,} combos · historical</div></div>")
    out.append(f"<div class='card'><div class='l'>Expected return per $1 bet</div><div class='v {cls(central['ev_per_dollar'])}'>"
               f"{pct(central['ev_per_dollar'], 2, True)}</div><div class='s'>{central['bets']:,} bets · central model</div></div>")
    if s100:
        o, c = s100.get("original"), s100.get("cap_protect")
        out.append(f"<div class='card'><div class='l'>$100 start, central model</div><div class='v'>"
                   f"{money(o['final_total'])} / {money(c['final_total'])}</div><div class='s'>all-in / capped+protected</div></div>")
    out.append("</div>")

    # ---- 1. predictive
    out.append("<h2>1. Predictive accuracy <span class='tag hist'>HISTORICAL</span></h2>"
               "<p>For every market at its :14 entry, the side the bot would judge best (its own <code>evaluate()</code>, "
               "midpoint basis) and whether that side won. 'Edge' = actual − implied; 'significant' = the 95% interval "
               "excludes the implied rate.</p>")
    out.append("<h3>Legs by entry chance</h3>" + table(
        ["Chance band", "Legs", "Implied", "Actual", "95% interval", "Edge", "Significant"],
        calib_rows(pred["legs_by_price"])) + f"<div class='box'>{calib_svg(pred['legs_by_price'])}</div>")
    out.append("<h3>Legs ≥ MIN_PROB: with a seller vs bid only</h3>"
               "<p>Legs with no seller under $1 are judged on the bid alone (the known demo issue).</p>" + table(
        ["Book", "Legs", "Implied", "Actual", "95% interval", "Edge", "Significant"], calib_rows(pred["legs_by_seller"])))
    out.append("<h3>Legs ≥ MIN_PROB by series</h3>" + table(
        ["Series", "Legs", "Implied", "Actual", "95% interval", "Edge", "Significant"], calib_rows(pred["legs_by_series"])))
    out.append("<h3>Combos the bot would build: actual vs independence-based fair price</h3>"
               "<p>Fair price = product of leg chances, which assumes the legs are independent. Crypto legs often move "
               "together, which would make 2+ legs fail at once more often than independence predicts.</p>" + table(
        ["Fair-price band", "Combos", "Implied", "Actual", "95% interval", "Edge", "Significant"], calib_rows(pred["combos_by_fair"])) +
        table(["Legs in combo", "Combos", "Implied", "Actual", "95% interval", "Edge", "Significant"], calib_rows(pred["combos_by_nlegs"])))
    out.append(f"<p>Combos with 2 or more losing legs: <b>{cb['multi_fail_observed']:.0f}</b> observed vs "
               f"<b>{cb['multi_fail_expected']:.1f}</b> expected if legs were independent.</p>")

    # ---- 2. viability
    out.append("<h2>2. Financial viability <span class='tag model'>MODEL</span></h2>"
               "<p>Every opportunity bet at a flat $1 (no compounding), so this is pure per-bet economics. "
               "Combo price = fair + premium; the bot accepts it only up to fair + 3¢ and at most 99¢. "
               "Kalshi's fee (7% × P × (1−P) per contract) is charged on buys and cash-out sales.</p>")
    rows = []
    for r in via["grid"]:
        a = r["all"]
        rows.append([f"{r['premium'] * 100:+.2f}¢", r["exit_mode"], a["bets"],
                     pct(a["win_rate"], 1), (pct(a["ev_per_dollar"], 2, True), cls(a["ev_per_dollar"])),
                     (f"{a['total_pnl_per_dollar']:+.2f}", cls(a["total_pnl_per_dollar"])),
                     a["cashouts"], a["cashout_sold_winner"],
                     (pct(r["calibration"]["ev_per_dollar"], 2, True), cls(r["calibration"]["ev_per_dollar"])),
                     (pct(r["validation"]["ev_per_dollar"], 2, True), cls(r["validation"]["ev_per_dollar"])),
                     (pct(r["test"]["ev_per_dollar"], 2, True), cls(r["test"]["ev_per_dollar"]))])
    out.append("<h3>Combo premium × cash-out outcome</h3>" + table(
        ["Premium", "Cash-out", "Bets", "Win rate", "EV per $1", "Total P&L ($1 bets)", "Cash-outs",
         "…sold a winner", "EV calib.", "EV valid.", "EV test"], rows, num_from=2))
    out.append("<h3>Quote availability (central otherwise)</h3>" + table(
        ["Chance a maker quotes", "Bets", "EV per $1", "Total P&L", "Not placed"],
        [[pct(r["quote_prob"], 0), r["all"]["bets"], (pct(r["all"]["ev_per_dollar"], 2, True), cls(r["all"]["ev_per_dollar"])),
          f"{r['all']['total_pnl_per_dollar']:+.2f}", e(r["all"]["not_placed"])] for r in via["availability"]]))
    tf = {(r["trigger_basis"], r["single_fill"]): r["all"] for r in via["trigger_fill"]}
    est, clo = tf.get(("estimate", "volume")), tf.get(("close", "volume"))
    if est and clo and est["bets"]:
        out.append(f"<p class='warn'>The cash-out rule is the biggest swing factor. Judged by the final minute's lows, "
                   f"{est['triggers']:,} of {est['bets']:,} bets ({est['triggers'] / est['bets']:.0%}) would trigger, and most "
                   f"of those sold combos that went on to win. Requiring the leg to still be low at the end of the "
                   f"minute gives {clo['triggers']:,} triggers and an EV of {pct(clo['ev_per_dollar'], 2, True)} instead of "
                   f"{pct(est['ev_per_dollar'], 2, True)}. The live bot (2 low readings 1 second apart) sits somewhere between.</p>")
    out.append("<h3>Cash-out trigger detection × single-leg fills</h3>"
               "<p>'estimate' uses the final minute's lows (may count dips the bot's 2-reading check would ignore); "
               "'close' requires the leg to still be low at the end of the minute.</p>" + table(
        ["Trigger basis", "Single-leg fill", "Bets", "Triggers", "EV per $1", "Total P&L"],
        [[r["trigger_basis"], r["single_fill"], r["all"]["bets"], r["all"]["triggers"],
          (pct(r["all"]["ev_per_dollar"], 2, True), cls(r["all"]["ev_per_dollar"])),
          f"{r['all']['total_pnl_per_dollar']:+.2f}"] for r in via["trigger_fill"]], num_from=2))

    # ---- 3. survival
    out.append("<h2>3. Bankroll survival <span class='tag model'>MODEL</span></h2>"
               "<p>Each sizing strategy replayed through the same windows, compounding, with cash locked until each "
               "payout arrives (the bot skips windows meanwhile). 'Exhausted' = it can never bet again (nothing pending, "
               "and the stake it would size is under the bot's $1 minimum). "
               f"Central model: premium {CENTRAL.premium * 100:+.2f}¢, quotes always available, partial ({CENTRAL.partial_fraction:.0%}) "
               f"cash-outs, sale = value − {CENTRAL.exit_haircut * 100:.0f}¢.</p>")
    for bal in (10, 100, 1000):
        rr = [r for r in surv["rows"] if r["scenario"] == "central" and r["delay"] == 30 and r["start"] == bal]
        out.append(f"<h3>Start ${bal:,} · central model · 30-min payout delay</h3>" + table(
            ["Strategy", "Final total", "Trading", "Protected", "Peak", "Max drawdown", "Bets", "W/L", "Cash-outs", "Exhausted"],
            [[LABELS[r["strategy"]], (money(r["final_total"]), cls(r["final_total"] - bal)), money(r["trading"]),
              money(r["protected"]), money(r["peak"]), pct(r["max_drawdown"], 1), r["bets"], f"{r['wins']}/{r['losses']}",
              r["cashouts"], day(r["ruined_at"])[:12] if r["ruined_at"] else "no"] for r in rr]))
    out.append("<h3>$100 start: balance over time (central, 30-min delay)</h3><div class='box'>"
               + curves_svg(surv["curves"], 100) + "</div>")
    rr = [r for r in surv["rows"] if r["scenario"] == "central" and r["start"] == 100]
    out.append("<h3>$100 start: payout delay sensitivity (final total)</h3>" + table(
        ["Strategy"] + [f"{d} min" for d in (0, 15, 30, 60)],
        [[LABELS[s]] + [money(next(r["final_total"] for r in rr if r["strategy"] == s and r["delay"] == d))
                        for d in (0, 15, 30, 60)] for s in STRATEGIES]))
    rr = [r for r in surv["rows"] if r["scenario"] in ("optimistic", "pessimistic") and r["start"] == 100]
    out.append("<h3>$100 start: cheaper vs costlier execution</h3>"
               f"<p>Cheaper: fair price (0¢), full cash-outs, full fills, 15-min delay. Costlier: +3¢, "
               f"quotes only half the time, failed cash-outs, 60-min delay. Note: 'failed' cash-outs mean the bot holds "
               f"every bet to settlement, which in this data <i>raised</i> returns, because most triggered cash-outs "
               f"sold combos that went on to win.</p>" + table(
        ["Strategy", "Cheaper: final", "Costlier: final", "Costlier: can't bet any more"],
        [[LABELS[s], money(next(r["final_total"] for r in rr if r["strategy"] == s and r["scenario"] == "optimistic")),
          money(next(r["final_total"] for r in rr if r["strategy"] == s and r["scenario"] == "pessimistic")),
          next(("yes" if r["ruined_at"] else "no") for r in rr if r["strategy"] == s and r["scenario"] == "pessimistic")]
         for s in STRATEGIES]))
    out.append(f"<h3>Ruin odds: whole days resampled {meta['bootstrap']} times (central, 30-min delay)</h3>" + table(
        ["Start", "Strategy", "P(can't bet any more)", "P(ends below half)", "5th pct final", "Median final", "95th pct final"],
        [[f"${r['start']:,}", LABELS[r["strategy"]], pct(r["p_ruin"], 1), pct(r["p_halved"], 1), money(r["p5_final"]),
          money(r["median_final"]), money(r["p95_final"])] for r in surv["bootstrap"]], num_from=2))

    # ---- 4. sweep
    sr = sw["split_ranges"]
    out.append("<h2>4. Parameter sweep (chronological, no peeking) <span class='tag model'>MODEL</span></h2>"
               f"<p>Calibration {day(sr['calibration'][0])[:12]}–{day(sr['calibration'][1])[:12]} ({sw['split_sizes']['calibration']} windows), "
               f"validation {day(sr['validation'][0])[:12]}–{day(sr['validation'][1])[:12]} ({sw['split_sizes']['validation']}), "
               f"test {day(sr['test'][0])[:12]}–{day(sr['test'][1])[:12]} ({sw['split_sizes']['test']}). "
               f"{len(sw['results'])} configurations of MIN_PROB × EXIT_BELOW × max legs were ranked by EV per $1 (central model) on "
               "calibration; the top 10 were checked on validation; only the baseline and the validation winner were run on test. "
               "Max legs and other non-baseline settings are variants, not the live bot.</p>")
    rows = []
    for r in sw["shortlist"]:
        rows.append([("baseline" if r["baseline"] else ""), r["MIN_PROB"], r["max_legs"] or "none", r["EXIT_BELOW"] or "off",
                     r["calibration"]["bets"], (pct(r["calibration"]["ev_per_dollar"], 2, True), cls(r["calibration"]["ev_per_dollar"])),
                     r["validation"]["bets"], (pct(r["validation"]["ev_per_dollar"], 2, True), cls(r["validation"]["ev_per_dollar"]))])
    b = sw["baseline"]
    rows.append(["<b>baseline</b>", b["MIN_PROB"], "none", b["EXIT_BELOW"], b["calibration"]["bets"],
                 (pct(b["calibration"]["ev_per_dollar"], 2, True), cls(b["calibration"]["ev_per_dollar"])),
                 b["validation"]["bets"], (pct(b["validation"]["ev_per_dollar"], 2, True), cls(b["validation"]["ev_per_dollar"]))])
    out.append("<h3>Top 10 on calibration, then validation</h3>" + table(
        ["", "MIN_PROB", "Max legs", "EXIT_BELOW", "Calib. bets", "Calib. EV", "Valid. bets", "Valid. EV"], rows, num_from=1))
    rows = []
    for label, t in sw["test"].items():
        c, s = t["config"], t["test"]
        rows.append([label, c["MIN_PROB"], c["max_legs"] or "none", c["EXIT_BELOW"] or "off", s["bets"],
                     pct(s["win_rate"], 1), (pct(s["ev_per_dollar"], 2, True), cls(s["ev_per_dollar"])),
                     (f"{s['total_pnl_per_dollar']:+.2f}", cls(s["total_pnl_per_dollar"]))])
    out.append("<h3>Untouched test period (run once)</h3>" + table(
        ["", "MIN_PROB", "Max legs", "EXIT_BELOW", "Bets", "Win rate", "EV per $1", "Total P&L"], rows))

    # ---- 5. validation
    out.append("<h2>5. Validation against the live bot <span class='tag hist'>HISTORICAL</span></h2>")
    if live and live.get("windows"):
        rows = [[day(r["close_ts"])[:18], r.get("live_legs", "—"), r.get("backtest_legs", "—"), r.get("matched", "—"),
                 e(", ".join(r.get("only_live", [])) or "—"), e(", ".join(r.get("only_backtest", [])) or "—")]
                for r in live["windows"] if r["status"] == "ok"]
        out.append("<p>Legs picked by the live cloud bot (its logs) vs the backtest's reconstruction for the same windows.</p>"
                   + table(["Window close", "Live legs", "Backtest legs", "Matched", "Only live", "Only backtest"], rows))
        if live.get("quotes_compared"):
            out.append(f"<p>Rebuilt :14 quotes vs the bot's logged quotes: {live['quotes_compared']} compared, "
                       f"{live['quotes_exact']} identical, {live['quotes_within_1c']} within 1¢ "
                       f"(mean |bid diff| {live['mean_abs_bid_diff'] * 100:.2f}¢, |ask diff| {live['mean_abs_ask_diff'] * 100:.2f}¢). "
                       "The bot scans a fraction of a second after :14:00; the backtest uses the last quote before :14:00 "
                       "so it can never see the future.</p>")
    else:
        out.append("<p>No live logs found in data/live/.</p>")

    # ---- assumptions
    out.append("<h2>Assumptions and limitations</h2><ul>" + "".join(f"<li>{x}</li>" for x in meta["assumptions"]) + "</ul>")
    out.append("</main></body></html>")
    return "".join(out)
