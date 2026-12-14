"""Read-only client for Kalshi's public market-data endpoints (no API key)."""
import time

import requests

BASE = "https://external-api.kalshi.com/trade-api/v2"


class Api:
    def __init__(self, base=BASE, min_interval=0.08, timeout=20):
        self.base = base
        self.min_interval = min_interval   # current pause between requests (adapts)
        self.floor_interval = min_interval  # never faster than this (~12/s)
        self.max_interval = 5.0             # never slower than this
        self.limited = 0                    # 429s seen
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "kalshi-backtest/1.0"
        self._last = 0.0
        self.calls = 0

    def get(self, path, params=None, retries=20):
        """GET with adaptive pacing: each 429 slows all later requests down (and
        honours Retry-After); each success speeds back up a little."""
        for attempt in range(retries + 1):
            wait = self.min_interval - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            self.calls += 1
            try:
                r = self.session.get(self.base + path, params=params, timeout=self.timeout)
            except requests.RequestException:
                if attempt == retries:
                    raise
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                if attempt == retries:
                    r.raise_for_status()
                if r.status_code == 429:
                    self.min_interval = min(self.max_interval, self.min_interval * 1.5)
                    self.limited += 1
                try:
                    wait = float(r.headers.get("Retry-After", ""))
                except ValueError:
                    wait = min(30, 1.5 * 2 ** min(attempt, 5))
                time.sleep(wait)
                continue
            r.raise_for_status()
            self.min_interval = max(self.floor_interval, self.min_interval * 0.98)
            return r.json()

    def paginate(self, path, key, params):
        params = dict(params)
        while True:
            data = self.get(path, params)
            yield from data.get(key, [])
            cursor = data.get("cursor")
            if not cursor:
                return
            params["cursor"] = cursor
