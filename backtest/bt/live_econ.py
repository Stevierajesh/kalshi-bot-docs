"""Parse the live bot's journal into one record per entry window (execution-economics study).

For every COMBO window: time, legs (ticker, side, chance, ask), the bot's fair, every quote's price,
the outcome (executed / no_acceptable_quote / cancelled / error), fill price, stake, contracts,
cash-out or held. Leg results come from data/kalshi.db, or from Kalshi's public /markets endpoint
for tickers the database doesn't have (no key needed).

    python -m bt.live_econ ../cloud-logs/kalshi-bot-20261214-1105.txt out/studies/live_windows.json
"""
import ast
import json
import re
import sys
import time

import requests

from . import db

API = "https://api.elections.kalshi.com/trade-api/v2/markets/{t}"
TS = re.compile(r"python\[\d+\]: (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+ INFO (.*)$")
LEG = re.compile(r"^\s+leg\s+(\S+)\s+(YES|NO)\s+chance ([\d.]+) \| ask (none under \$1|[\d.]+)")
PLAN = re.compile(r"^plan: COMBO \S+ x(\d+) legs, fair ([\d.]+) \| stake \$([\d.]+) of \$([\d.]+)")
QUOTE = re.compile(r"^\s+(?:quote \S+|ignoring quote) at ([\d.]+) \((acceptable|outside)")
RESULT = re.compile(r"^result: (\{.*\})")
EXIT = re.compile(r"^exit: (\{.*\})")
SHAKY = re.compile(r"^\s+shaky\s+(\S+)\s+(YES|NO)\s+chance ([\d.]+), but ([\d.]+) within")


def parse(path):
    wins, cur, legs, shaky = [], None, [], []
    for line in open(path, errors="replace"):
        m = TS.search(line)
        if not m:
            continue
        ts, msg = m.groups()
        if msg.startswith("scanned "):
            legs, cur, shaky = [], None, []
            continue
        g = LEG.match(msg)
        if g:
            t, side, p, ask = g.groups()
            legs.append({"ticker": t, "side": side.lower(), "p": float(p),
                         "ask": None if ask.startswith("none") else float(ask)})
            continue
        g = SHAKY.match(msg)
        if g:  # shaky-leg filter (from Dec 14): the leg is not in the combo
            legs = [l for l in legs if l["ticker"] != g.group(1)]
            shaky.append({"ticker": g.group(1), "side": g.group(2).lower(), "p": float(g.group(3)), "low": float(g.group(4))})
            continue
        g = PLAN.match(msg)
        if g:
            cur = {"ts": ts, "n_legs": int(g.group(1)), "fair": float(g.group(2)), "stake": float(g.group(3)),
                   "balance": float(g.group(4)), "legs": legs, "shaky": shaky, "quotes": [], "status": None, "exit": None}
            wins.append(cur)
            continue
        if cur is None:
            continue
        g = QUOTE.match(msg)
        if g:
            cur["quotes"].append(float(g.group(1)))
            continue
        g = RESULT.match(msg)
        if g and cur["status"] is None:
            try:
                r = ast.literal_eval(g.group(1))
            except Exception:
                r = {"status": "unparsed"}
            cur["status"] = r.get("status")
            cur["price"] = r.get("price")
            cur["contracts"] = r.get("contracts_held")
            continue
        g = EXIT.match(msg)
        if g:
            try:
                cur["exit"] = ast.literal_eval(g.group(1))
            except Exception:
                cur["exit"] = {"exit": "unparsed"}
    return wins


def leg_results(wins):
    con = db.connect()
    tickers = {l["ticker"] for w in wins for l in w["legs"]}
    res = {}
    for t in tickers:
        r = con.execute("SELECT result FROM markets WHERE ticker=?", (t,)).fetchone()
        if r and r["result"] in ("yes", "no"):
            res[t] = r["result"]
    s = requests.Session()
    for t in sorted(tickers - set(res)):
        for attempt in range(5):
            r = s.get(API.format(t=t), timeout=20)
            if r.status_code == 429:
                time.sleep(1 + attempt)
                continue
            if r.ok:
                v = r.json().get("market", {}).get("result")
                if v in ("yes", "no"):
                    res[t] = v
            break
        time.sleep(0.12)
    return res


def main():
    src, out = sys.argv[1], sys.argv[2]
    wins = parse(src)
    res = leg_results(wins)
    for w in wins:
        for l in w["legs"]:
            l["result"] = res.get(l["ticker"])
        known = all(l["result"] for l in w["legs"])
        w["combo_won"] = all(l["result"] == l["side"] for l in w["legs"]) if known else None
    json.dump(wins, open(out, "w"), indent=1)
    print(f"{len(wins)} combo windows, {sum(w['status'] == 'executed' for w in wins)} executed, "
          f"{sum(w['combo_won'] is None for w in wins)} with unknown results")


if __name__ == "__main__":
    main()
