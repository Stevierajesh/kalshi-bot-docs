"""Offline tests on made-up data:  python -m unittest discover -s tests"""
import math
import unittest

from bt import botlink
from bt.botlink import C, bot, settings
from bt.execution import CENTRAL, simulate
from bt.portfolio import Sizing, run
from bt.snapshot import Quote, entry_quote, market_dict
from bt.strategy import Mkt, Window, market_index, plan_window, select_legs

CLOSE = 1_800_000_000 - 1_800_000_000 % 900
COLLS = [{"collection_ticker": "COLL", "size_min": 2, "size_max": 0,
          "series": {s: False for s in C.SERIES}}]


def candle(end, bid, ask, **kw):
    c = {"end_ts": end, "bid_open": bid, "bid_high": bid, "bid_low": bid, "bid_close": bid,
         "ask_open": ask, "ask_high": ask, "ask_low": ask, "ask_close": ask, "volume": 10_000}
    c.update(kw)
    return c


def mkt(series, bid, ask, result="yes", close=CLOSE, exit_candle=None, volume=10_000):
    m = Mkt(f"{series}-T", series, f"{series}-E", close, result,
            Quote(bid, ask, close - 60), volume)
    m.exit = exit_candle or candle(close, bid, ask)
    return m


class NoLookAhead(unittest.TestCase):
    def test_entry_quote_ignores_later_candles(self):
        entry = CLOSE - 60
        cs = [candle(entry - 60, 0.50, 0.52), candle(entry, 0.985, 0.99)]
        q1 = entry_quote(cs, entry)
        cs2 = cs + [candle(CLOSE, 0.01, 0.02)]           # a crash after entry
        q2 = entry_quote(cs2, entry)
        self.assertEqual((q1.bid, q1.ask, q1.end_ts), (q2.bid, q2.ask, q2.end_ts))
        self.assertLessEqual(q2.end_ts, entry)

    def test_carries_forward_last_quote_not_future(self):
        entry = CLOSE - 60
        cs = [candle(entry - 120, 0.97, 0.99), candle(entry + 60, 0.10, 0.20)]
        q = entry_quote(cs, entry)
        self.assertEqual(q.bid, 0.97)

    def test_selection_unchanged_by_exit_minute(self):
        w1 = Window(CLOSE, [mkt("KXBTC15M", 0.985, 0.99), mkt("KXETH15M", 0.005, 0.01)])
        w2 = Window(CLOSE, [mkt("KXBTC15M", 0.985, 0.99, exit_candle=candle(CLOSE, 0.1, 0.2)),
                            mkt("KXETH15M", 0.005, 0.01, exit_candle=candle(CLOSE, 0.9, 0.95))])
        legs = lambda w: [(l.market_ticker, l.side, l.price) for l in select_legs(w)]
        self.assertEqual(legs(w1), legs(w2))


class BotFidelity(unittest.TestCase):
    def test_same_as_bot_pick_leg(self):
        for bid, ask in [(0.985, 0.99), (0.98, 1.0), (0.005, 0.01), (0.5, 0.52), (1.0, 1.0)]:
            m = mkt("KXBTC15M", bid, ask)
            ours = select_legs(Window(CLOSE, [m]))
            theirs = bot.pick_leg("KXBTC15M", market_dict(m.ticker, m.event, m.quote))
            self.assertEqual(ours[0] if ours else None, theirs)

    def test_plan_combo_single_none(self):
        both = Window(CLOSE, [mkt("KXBTC15M", 0.985, 0.99), mkt("KXETH15M", 0.005, 0.01)])
        self.assertEqual(plan_window(both, COLLS).kind, "COMBO")
        one = Window(CLOSE, [mkt("KXBTC15M", 0.985, 0.99)])
        self.assertEqual(plan_window(one, COLLS).kind, "SINGLE")
        no_seller = Window(CLOSE, [mkt("KXBTC15M", 0.985, 1.0)])
        self.assertEqual(plan_window(no_seller, COLLS).kind, "SKIP")
        self.assertEqual(plan_window(Window(CLOSE, [mkt("KXBTC15M", 0.5, 0.52)]), COLLS).kind, "NONE")

    def test_max_legs_variant(self):
        w = Window(CLOSE, [mkt(s, 0.985, 0.99) for s in C.SERIES[:5]])
        self.assertEqual(len(plan_window(w, COLLS).legs), 5)
        self.assertEqual(len(plan_window(w, COLLS, max_legs=3).legs), 3)

    def test_backtest_does_not_read_bot_env(self):
        self.assertEqual(botlink.DEFAULTS["MIN_PROB"], 0.98)


def combo_window(results=("yes", "no"), exit_btc=None):
    return Window(CLOSE, [mkt("KXBTC15M", 0.985, 0.99, results[0], exit_candle=exit_btc),
                          mkt("KXETH15M", 0.005, 0.01, results[1])])


class Execution(unittest.TestCase):
    def test_combo_premium_acceptance(self):
        w = combo_window()
        p = plan_window(w, COLLS)
        self.assertTrue(simulate(p, w, market_index(w), CENTRAL.but(premium=0.0)).placed)
        o = simulate(p, w, market_index(w), CENTRAL.but(premium=0.04))
        self.assertEqual(o.reason, "no_acceptable_quote")       # above fair + 3c

    def test_price_cap_at_99c(self):
        w = Window(CLOSE, [mkt("KXBTC15M", 0.999, 1.0), mkt("KXETH15M", 0.0, 0.001)])
        p = plan_window(w, COLLS)
        o = simulate(p, w, market_index(w), CENTRAL.but(premium=0.0135))
        self.assertEqual(o.reason, "no_acceptable_quote")       # 0.9985 > 0.99 cap

    def test_win_and_loss_payout(self):
        w = combo_window()
        p = plan_window(w, COLLS)
        o = simulate(p, w, market_index(w), CENTRAL.but(premium=0.0))
        self.assertTrue(o.won)
        price = o.price
        self.assertAlmostEqual(o.r_settle, 1 / (price + 0.07 * price * (1 - price)), places=6)
        lost = combo_window(results=("no", "no"))
        o2 = simulate(plan_window(lost, COLLS), lost, market_index(lost), CENTRAL)
        self.assertFalse(o2.won)
        self.assertEqual(o2.r_settle, 0.0)

    def test_exit_modes(self):
        crash = candle(CLOSE, 0.985, 0.99, bid_low=0.40, ask_low=0.45)
        w = combo_window(results=("no", "no"), exit_btc=crash)
        p, mk = plan_window(w, COLLS), market_index(w)
        sc = CENTRAL.but(premium=0.0)   # +1.35c would exceed the bot's 99c cap here
        full = simulate(p, w, mk, sc.but(exit_mode="full"))
        part = simulate(p, w, mk, sc.but(exit_mode="partial", partial_fraction=0.5))
        fail = simulate(p, w, mk, sc.but(exit_mode="failed"))
        for o in (full, part, fail):
            self.assertTrue(o.triggered)
        self.assertGreater(full.r_now, part.r_now)
        self.assertEqual(fail.r_now, 0.0)
        self.assertAlmostEqual(part.r_now, full.r_now / 2, places=6)
        with settings(EXIT_BELOW=0.0):
            self.assertFalse(simulate(p, w, mk, sc).triggered)

    def test_trigger_basis_close_is_stricter(self):
        dip = candle(CLOSE, 0.985, 0.99, bid_low=0.40, ask_low=0.45)   # recovered by the close
        w = combo_window(exit_btc=dip)
        p, mk = plan_window(w, COLLS), market_index(w)
        sc = CENTRAL.but(premium=0.0)
        self.assertTrue(simulate(p, w, mk, sc.but(trigger_basis="estimate")).triggered)
        self.assertFalse(simulate(p, w, mk, sc.but(trigger_basis="close")).triggered)

    def test_quote_availability_is_deterministic(self):
        w = combo_window()
        p, mk = plan_window(w, COLLS), market_index(w)
        a = [simulate(p, w, mk, CENTRAL.but(quote_prob=0.5)).placed for _ in range(5)]
        self.assertEqual(len(set(a)), 1)

    def test_single_volume_cap(self):
        w = Window(CLOSE, [mkt("KXBTC15M", 0.985, 0.99, volume=3)])
        o = simulate(plan_window(w, COLLS), w, market_index(w), CENTRAL.but(single_fill="volume"))
        self.assertAlmostEqual(o.max_stake, 3 * (0.99 + 0.07 * 0.99 * 0.01), places=6)
        w0 = Window(CLOSE, [mkt("KXBTC15M", 0.985, 0.99, volume=0)])
        self.assertEqual(simulate(plan_window(w0, COLLS), w0, market_index(w0), CENTRAL).reason, "no_fill")


class FakeOutcome:
    def __init__(self, mult, placed=True):
        self.placed, self.reason, self.kind = placed, "ok", "COMBO"
        self.max_stake, self.r_now, self.r_settle = math.inf, 0.0, mult
        self.won, self.void, self.sold_fraction, self.triggered, self.price = mult > 0, False, 0.0, False, 0.5


def windows(n):
    return [Window(CLOSE + i * 900) for i in range(n)]


class Sizing_(unittest.TestCase):
    def test_original_all_in(self):
        ws = windows(3)
        r = run(ws, {ws[0].close_ts: FakeOutcome(2.0)}, Sizing("original"), 100, 0)
        self.assertEqual(r.final_total, 200)

    def test_cap_refills_from_profits(self):
        ws = windows(4)
        outs = {ws[0].close_ts: FakeOutcome(5.0), ws[2].close_ts: FakeOutcome(0.0)}
        r = run(ws, outs, Sizing("cap"), 100, 0)
        self.assertEqual(r.final_total, 400)        # 100 -> 500, then lose 100

    def test_protected_profits_never_refill(self):
        ws = windows(6)
        outs = {ws[0].close_ts: FakeOutcome(5.0),    # 100 -> 500: 400 protected
                ws[2].close_ts: FakeOutcome(0.0),    # lose the 100 trading bankroll
                ws[4].close_ts: FakeOutcome(2.0)}    # would win, but bankroll is empty
        r = run(ws, outs, Sizing("cap_protect"), 100, 0)
        self.assertEqual(r.protected, 400)
        self.assertEqual(r.final_trading, 0)
        self.assertEqual(r.bets, 2)
        self.assertIsNotNone(r.ruined_at)

    def test_percent(self):
        ws = windows(2)
        r = run(ws, {ws[0].close_ts: FakeOutcome(0.0)}, Sizing("percent", 0.5), 100, 0)
        self.assertEqual(r.final_total, 50)
        self.assertIsNone(r.ruined_at)

    def test_percent_ruined_when_stake_under_1(self):
        ws = windows(3)
        r = run(ws, {ws[0].close_ts: FakeOutcome(0.0)}, Sizing("percent", 0.5), 3, 0)
        self.assertEqual(r.final_total, 1.5)        # 50% of $1.50 < $1: can't bet again
        self.assertIsNotNone(r.ruined_at)

    def test_tiered_100_then_50(self):
        ws = windows(4)
        outs = {ws[0].close_ts: FakeOutcome(2.0), ws[2].close_ts: FakeOutcome(0.0)}
        r = run(ws, outs, Sizing("tiered"), 10, 0)   # $10 all-in -> $20, then 50%: lose $10
        self.assertEqual(r.final_total, 10)
        self.assertEqual(r.bets, 2)

    def test_settlement_delay_locks_cash(self):
        ws = windows(4)
        outs = {w.close_ts: FakeOutcome(1.02) for w in ws}
        fast = run(ws, outs, Sizing("original"), 100, 0)
        slow = run(ws, outs, Sizing("original"), 100, 30)   # cash back after 2 windows
        self.assertEqual(fast.bets, 4)
        self.assertLess(slow.bets, 4)
        self.assertGreater(slow.skipped_locked, 0)


if __name__ == "__main__":
    unittest.main()
