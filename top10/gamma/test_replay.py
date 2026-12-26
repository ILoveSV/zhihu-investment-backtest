"""从归档订单反向核对两只样本的全部模拟。"""
import unittest
from collections import defaultdict
from replay import (COMMON, END, EQUITY, FEE, HERE, YEAR, calendar, index, quotes,
                    read, schedule, signal)


class Audit(unittest.TestCase):
    def test_dates(self):
        rows = read(HERE / "signals.csv")
        self.assertEqual(len(rows), 19)
        for start in (YEAR, COMMON):
            subset = [r for r in rows if r["起始日"] == start]
            self.assertEqual([r["交易日"] for r in subset], schedule(start))
            self.assertEqual(sum(int(r["是否加投"]) for r in subset), 4)
            for r in subset:
                day, previous = r["交易日"], r["观察日"]
                self.assertLess(previous, day)
                self.assertEqual(calendar[calendar.index(day) - 1], previous)
                closes = [x["close"] for d, x in index.items() if d < day]
                avg = sum(closes[-250:]) / 250
                self.assertAlmostEqual(avg, float(r["均线250"]), places=5)
                self.assertEqual(closes[-1] < avg, bool(int(r["是否加投"])))
        before = signal(YEAR, 250)
        prior = index[YEAR]["close"]
        try:
            index[YEAR]["close"] = prior * .1
            self.assertEqual(signal(YEAR, 250), before)
        finally:
            index[YEAR]["close"] = prior

    def test_rebuild(self):
        def key(r):
            return r["方案"], r["起始日"], r["成交价"]
        orders = defaultdict(lambda: defaultdict(list))
        for trade in read(HERE / "orders.csv"):
            orders[key(trade)][trade["日期"]].append(trade)
        rows = [r for f in ("monthly.csv", "quarter.csv", "shen.csv") for r in read(HERE / f)]
        self.assertEqual(len(rows), 48)
        self.assertEqual(len(orders), len(rows))
        for row in rows:
            name, start, phase = key(row)
            initial = cash = high = float(row["初始预算元"])
            fees = dd = due = gross = 0.
            held = defaultdict(float)
            for day in calendar[calendar.index(start):calendar.index(END)+1]:
                if day == "2026-01-19":
                    due = .123 * held[EQUITY]
                if day == "2026-01-27":
                    cash += due
                    due = 0.
                for trade in orders[key(row)][day]:
                    code, units = trade["代码"], float(trade["成交份额"])
                    price = quotes[code][day][phase]
                    self.assertEqual(price, float(trade["单价"]))
                    fee = abs(units) * price * FEE
                    self.assertAlmostEqual(fee, float(trade["佣金元"]), places=5)
                    held[code] += units
                    cash -= units * price + fee
                    gross += units * price + fee
                    fees += fee
                    self.assertGreaterEqual(held[code], -1e-7)
                    self.assertGreaterEqual(cash, -1e-5)
                    self.assertAlmostEqual(cash, float(trade["余额元"]), places=5)
                value = cash + due + sum(n * quotes[c][day]["close"] for c, n in held.items())
                high = max(high, value)
                dd = max(dd, 1 - value / high)
            if "累计投入元" in row:
                self.assertAlmostEqual(gross, float(row["累计投入元"]), places=4)
            self.assertAlmostEqual(value, float(row["期末权益元"]), places=3)
            self.assertAlmostEqual(fees, float(row["累计佣金元"]), places=3)
            self.assertAlmostEqual((value / initial - 1) * 100, float(row["净收益率_pct"]), places=5)
            self.assertAlmostEqual(dd * 100, float(row["最大回撤_pct"]), places=5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
