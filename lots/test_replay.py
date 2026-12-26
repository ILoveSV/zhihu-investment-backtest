"""运行 python3 -B lots/test_replay.py。"""
import csv
import unittest
from collections import defaultdict
from decimal import Decimal as D, ROUND_HALF_UP

from replay import (CAPITAL, HERE, LABELS, METHODS, START, Market, commission,
                    execute, plan, replay)


class ReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = Market()

    def test_cash_cap_and_minimum(self):
        self.assertEqual(commission(D("1010"), D(0)), D("0.51"))
        self.assertEqual(commission(D("1010"), D(5)), D(5))
        self.assertEqual(commission(D("20000"), D(5)), D(10))
        self.assertEqual(execute(D(100), 100, D(1), D(5)), (D(100), 0, D(0)))
        self.assertEqual(execute(D(205), 300, D(1), D(5)), (D(0), 200, D(5)))
        self.assertEqual(execute(D(0), -100, D(1), D(5)), (D(95), -100, D(5)))

    def test_lots_and_priority(self):
        weights = {"b": D(".3"), "a": D(".3"), "c": D(".4")}
        marks = {"a": D(2), "b": D(2), "c": D(4), "d": D(1)}
        orders, _ = plan(weights, D(1000), marks, {"d": 100}, METHODS["就近"])
        self.assertEqual(orders, [("d", -100), ("c", 100), ("a", 200), ("b", 200)])
        orders, zeros = plan(weights, D(500), marks, {"d": 100}, METHODS["向下"])
        self.assertEqual((orders, zeros), ([("d", -100)], 3))

    def test_signal_dates_and_missing_data(self):
        m = self.m
        self.assertEqual([len(m.books[k]) for k in ("sany", "white", "allweather")], [29, 130, 125])
        self.assertEqual(m.books["sany"]["2026-06-11"][0], "2026-06-07")
        self.assertEqual(m.books["sany_initial"]["2026-06-11"][1]["sh510310"], D(".396"))
        self.assertEqual(m.books["white"]["2026-06-11"][1], {})
        self.assertNotIn("2026-07-30", m.books["white"])
        self.assertNotIn("2026-06-18", m.books["allweather"])
        self.assertNotIn("2026-12-25", m.books["allweather"])
        self.assertNotIn("2026-12-25", m.books["white"])

    def test_no_future_quotes_in_decision(self):
        m = Market()
        def run():
            return replay(m, "allweather", "open", "向下", D(5))
        _, ledger, orders = run()
        day = "2026-09-15"
        for c in m.bars[day]:
            m.bars[day][c]["close"] *= 2
        _, changed, new_orders = run()
        self.assertEqual([r for r in ledger if r["日期"] < day], [r for r in changed if r["日期"] < day])
        self.assertEqual([r for r in orders if r["日期"] <= day], [r for r in new_orders if r["日期"] <= day])
        for c in m.bars[day]:
            m.bars[day][c]["open"] *= 2
        _, _, revised = run()
        def instructions(rows):
            return [(r["代码"], r["委托份额"]) for r in rows if r["日期"] == day]
        self.assertTrue(instructions(orders))
        self.assertEqual(instructions(orders), instructions(revised))

    def test_dividend_and_halt(self):
        _, ledger, orders = replay(self.m, "allweather", "open", "向下", D(5))
        daily = {r["日期"]: r for r in ledger}
        self.assertEqual(daily["2026-11-10"]["应收余额"], D(190))
        self.assertEqual(daily["2026-11-12"]["应收余额"], D(190))
        self.assertEqual(daily["2026-11-13"]["应收余额"], D(0))
        self.assertEqual(daily["2026-11-13"]["红利入账"], D(190))
        halted = [r for r in orders if r["状态"] == "停牌或缺价"]
        self.assertEqual([(r["日期"], r["代码"], r["成交份额"], r["佣金"]) for r in halted],
                         [("2026-12-25", "sz159509", 0, D(0))])

    def test_rebuild_all_cash_and_positions(self):
        """从每个情景的成交逐日重建持仓和权益，包含拆分、应收红利及到账。"""
        self.check_ledger(self.m, "summary.csv")

    def test_audited_halts(self):
        m = Market(audited=True)
        self.assertLess(self.m.halts, m.halts)
        self.assertIn(("2026-06-25", "sh513310", "open"), m.halts)
        _, _, orders = replay(m, "allweather", "open", "向下", D(5))
        halted = [r for r in orders if (r["日期"], r["代码"]) == ("2026-06-25", "sh513310")]
        self.assertEqual([(r["状态"], r["成交份额"], r["佣金"]) for r in halted], [("停牌或缺价", 0, D(0))])
        self.check_ledger(m, "summary_audited.csv")

    def check_ledger(self, m, filename):
        with (HERE / filename).open(encoding="utf-8-sig", newline="") as f:
            expected = list(csv.DictReader(f))
        self.assertEqual(len(expected), 56)
        labels = {v: k for k, v in LABELS.items()}
        for row in expected:
            account = labels[row["样本"]]
            phase, method, minimum = row["成交价"], row["取整"], D(row["最低佣金元"])
            summary, ledger, orders = replay(m, account, phase, method, minimum)
            self.assertEqual({k: str(v) for k, v in summary.items()}, row)
            self.assertEqual(len(ledger), 134)
            self.assertEqual(ledger[0]["日期"], START)
            trades = defaultdict(list)
            for trade in orders:
                trades[trade["日期"]].append(trade)
            cash, held, due = CAPITAL, defaultdict(int), defaultdict(D)
            for line in ledger:
                day = line["日期"]
                cash += due.pop(day, D(0))
                for c, amount, pay in m.dividends[day]:
                    due[pay] += held[c] * amount
                for c, ratio in m.splits[day].items():
                    held[c] *= ratio
                bought = False
                for trade in trades[day]:
                    code, units = trade["代码"], trade["成交份额"]
                    self.assertLess(trade["信号日"], day)
                    self.assertEqual(units % 100, 0)
                    if trade["委托份额"] > 0:
                        bought = True
                    else:
                        self.assertFalse(bought)
                    if units:
                        self.assertNotIn((day, code, phase), m.halts)
                        self.assertEqual(trade["成交单价"], m.bars[day][code][phase])
                        gross = abs(units) * trade["成交单价"]
                        cost = (gross / 2000).quantize(D("0.01"), rounding=ROUND_HALF_UP)
                        self.assertEqual(trade["佣金"], max(cost, minimum))
                        cash -= units * trade["成交单价"] + trade["佣金"]
                    else:
                        self.assertEqual(trade["佣金"], D(0))
                    held[code] += units
                    self.assertGreaterEqual(held[code], 0)
                    self.assertGreaterEqual(cash, D(0))
                    self.assertEqual(cash, trade["余款"])
                value = sum(n * m.bars[day][c]["close"] for c, n in held.items() if n)
                self.assertEqual(cash, line["现金"])
                self.assertEqual(cash + value + sum(due.values()), line["收盘权益"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
