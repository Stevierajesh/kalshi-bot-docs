"""
Web dashboard for the Kalshi bot.

Run:  python dashboard.py          → opens http://localhost:8601
      python dashboard.py --no-browser

Read-only: it never talks to Kalshi and never loads your API key. It only reads
the files the bot writes into its log folders (logs, logs-demo, logs-live, ...):
status.json, events.jsonl and cycles.csv. Every logs* folder next to this file
shows up as its own tab, so the demo and live bots can be watched side by side.

Settings (environment variables, or lines in .env.dashboard next to this file):
  DASHBOARD_PASSWORD  if set, the browser asks for it (any username works)
  DASHBOARD_HOST      127.0.0.1 (default, this computer only) or 0.0.0.0 (reachable
                      from other machines; refused unless a password is set)
  DASHBOARD_PORT      default 8601
"""
import ast
import csv
import hmac
import json
import logging
import os
import re
import sys

from flask import Flask, Response, jsonify, request, send_from_directory

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(HERE, ".env.dashboard"))  # never overrides real env vars
except ImportError:
    pass

STATIC = os.path.join(HERE, "static")
PORT = int(os.environ.get("DASHBOARD_PORT", "8601"))
HOST = os.environ.get("DASHBOARD_HOST", "127.0.0.1")
PASSWORD = os.environ.get("DASHBOARD_PASSWORD", "")
LOG_FILES = ("status.json", "events.jsonl", "cycles.csv")

app = Flask(__name__, static_folder=STATIC, static_url_path="/static")


@app.before_request
def require_password():
    """Simple password check (HTTP Basic auth). Off when no password is set."""
    if not PASSWORD:
        return None
    auth = request.authorization
    if auth and auth.password is not None and hmac.compare_digest(
            auth.password.encode(), PASSWORD.encode()):
        return None
    return Response("Password required.", 401,
                    {"WWW-Authenticate": 'Basic realm="kalshi-bot dashboard"'})


# --- reading the bot's files -------------------------------------------------
def log_dirs():
    """Every logs* folder next to this file that the bot has written to."""
    out = []
    for name in sorted(os.listdir(HERE)):
        path = os.path.join(HERE, name)
        if (name.startswith("logs") and os.path.isdir(path)
                and any(os.path.exists(os.path.join(path, f)) for f in LOG_FILES)):
            out.append(name)
    return out


def chosen_dir():
    """The folder named in ?dir=, if it is one of ours (never an arbitrary path)."""
    dirs = log_dirs()
    name = request.args.get("dir")
    if name in dirs:
        return name
    return dirs[0] if dirs else None


def pid_alive(pid):
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except PermissionError:
        return True  # exists, owned by another user
    except (ProcessLookupError, OverflowError, ValueError, TypeError):
        return False
    return True


def read_status(d):
    try:
        with open(os.path.join(HERE, d, "status.json")) as f:
            s = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    s["alive"] = pid_alive(s.get("pid"))
    return s


def read_events(d, max_bytes=3_000_000):
    """Recent events (the last few MB of events.jsonl, so it stays fast for weeks)."""
    out = []
    try:
        with open(os.path.join(HERE, d, "events.jsonl"), "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            data = f.read()
    except OSError:
        return out
    lines = data.decode("utf-8", "replace").splitlines()
    if size > max_bytes:
        lines = lines[1:]  # first line was probably cut in half
    for line in lines:
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return out


def parse_cell(text):
    """cycles.csv stores result/exit as Python dicts written with str()."""
    if isinstance(text, str) and text.startswith("{"):
        try:
            return ast.literal_eval(text)
        except (ValueError, SyntaxError):
            return text
    return text


def to_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def outcome(row):
    """One word for how a window went."""
    result, exit_ = row.get("result"), row.get("exit")
    if isinstance(result, str):
        return {"no qualifying legs": "no_legs", "stake under $1": "too_small",
                "dry run": "dry_run", "skipped": "skipped"}.get(result, "other")
    if not isinstance(result, dict):
        return "other"
    status = result.get("status")
    if status == "error":
        return "error"
    if status in ("no_acceptable_quote", "stake_too_small", "no_seller_under_1", "cancelled"):
        return "no_fill"
    if status == "order_placed" and not to_float(result.get("filled")):
        return "no_fill"
    if isinstance(exit_, dict):
        return {"cashed_out": "cashed_out", "held_to_settlement": "held",
                "monitor_error": "monitor_error"}.get(exit_.get("exit"), "bet")
    return "bet"


def read_cycles(d):
    rows = []
    try:
        with open(os.path.join(HERE, d, "cycles.csv"), newline="") as f:
            for r in csv.DictReader(f):
                r["result"] = parse_cell(r.get("result"))
                r["exit"] = parse_cell(r.get("exit"))
                r["balance"] = to_float(r.get("balance"))
                r["stake"] = to_float(r.get("stake"))
                r["outcome"] = outcome(r)
                rows.append(r)
    except OSError:
        pass
    return rows


# --- pages and API -------------------------------------------------------------
@app.get("/")
def index():
    return send_from_directory(STATIC, "index.html")


@app.get("/api/overview")
def api_overview():
    """Status of every bot, plus stats and the balance curve for the chosen one."""
    d = chosen_dir()
    bots = []
    for name in log_dirs():
        s = read_status(name) or {}
        bots.append({"dir": name, "env": s.get("env"), "dry_run": s.get("dry_run"),
                     "state": s.get("state"), "alive": s.get("alive", False)})
    if d is None:
        return jsonify({"bots": [], "dir": None, "status": None, "stats": None, "balance": []})

    cycles = read_cycles(d)
    counts = {}
    for c in cycles:
        counts[c["outcome"]] = counts.get(c["outcome"], 0) + 1
    balance = [{"t": c["window_close"], "v": c["balance"]} for c in cycles if c["balance"] is not None]
    stats = {
        "windows": len(cycles),
        "bets": sum(counts.get(k, 0) for k in ("bet", "held", "cashed_out", "monitor_error")),
        "held": counts.get("held", 0),
        "cashed_out": counts.get("cashed_out", 0),
        "no_fill": counts.get("no_fill", 0),
        "no_legs": counts.get("no_legs", 0),
        "dry_run": counts.get("dry_run", 0),
        "errors": counts.get("error", 0) + counts.get("monitor_error", 0)
                  + sum(1 for e in read_events(d) if e.get("event") == "error"),
        "first_balance": balance[0]["v"] if balance else None,
        "last_balance": balance[-1]["v"] if balance else None,
    }
    return jsonify({"bots": bots, "dir": d, "status": read_status(d), "stats": stats,
                    "balance": balance[-2000:]})


@app.get("/api/cycles")
def api_cycles():
    d = chosen_dir()
    limit = min(int(request.args.get("limit", 100)), 2000)
    rows = list(reversed(read_cycles(d))) if d else []
    return jsonify({"total": len(rows), "cycles": rows[:limit]})


@app.get("/api/events")
def api_events():
    d = chosen_dir()
    kind = request.args.get("type", "")
    limit = min(int(request.args.get("limit", 150)), 2000)
    events = list(reversed(read_events(d))) if d else []
    if kind:
        events = [e for e in events if e.get("event") in kind.split(",")]
    return jsonify({"total": len(events), "events": events[:limit]})


class QuietRequests(logging.Filter):
    """Hide the line Flask prints for every successful request (the page polls
    every 2 seconds). Errors and failed requests still show."""
    def filter(self, record):
        return not re.search(r'" (200|304) ', record.getMessage())


def main():
    logging.getLogger("werkzeug").addFilter(QuietRequests())
    local_only = HOST in ("127.0.0.1", "localhost", "::1")
    if not local_only and not PASSWORD:
        sys.exit(f"Refusing to listen on {HOST} without a password. "
                 "Set DASHBOARD_PASSWORD (e.g. in .env.dashboard) first.")
    if "--no-browser" not in sys.argv:
        import threading
        import webbrowser
        threading.Timer(1.0, lambda: webbrowser.open(f"http://localhost:{PORT}")).start()
    print(f"Dashboard: http://{'localhost' if local_only else HOST}:{PORT}  "
          f"(password {'on' if PASSWORD else 'off'}, Ctrl+C to stop)")
    app.run(host=HOST, port=PORT, debug=False)


if __name__ == "__main__":
    main()
