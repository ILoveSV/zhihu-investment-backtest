"""独立从价格表和订单，重建触发、余额、收益、峰值仓位及回撤。"""
import csv
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(name):
    with (HERE / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def key(r):
    return r["起始日"], r["节奏"], r["成交价"], r["方案"]


def main():
    quotes = {r["date"]: r for r in read("prices.csv")}
    days = sorted(quotes)
    assert len(days) == 298
    plans = defaultdict(list)
    for s in read("signals.csv"):
        idx = days.index(s["执行日"])
        before = days[idx - 120:idx]
        assert len(before) == 120 and before[-1] == s["观察日"] < s["计划日"] <= days[idx]
        assert s["计划日"] >= s["起始日"] > "2026-04-07"
        avg = sum(float(quotes[d]["close"]) for d in before) / 120
        assert abs(avg - float(s["均线120"])) < 1e-8
        assert float(s["前收盘"]) == float(quotes[before[-1]]["close"])
        assert int(s["触发"]) == (float(s["前收盘"]) < avg)
        plans[s["起始日"], s["节奏"]].append(s)
    orders = defaultdict(dict)
    for trade in read("orders.csv"):
        group = orders[key(trade)]
        assert trade["日期"] not in group
        group[trade["日期"]] = trade
    results = read("results.csv")
    assert len(plans) == 6 and len(results) == len(orders) == len(set(map(key, results))) == 36
    for r in results:
        start, mode, phase, kind = key(r)
        plan = plans[start, mode]
        n, hits = len(plan), sum(int(s["触发"]) for s in plan)
        allowed = Counter(s["执行日"] for s in plan if kind != "低于均线" or int(s["触发"]))
        trades = orders[key(r)]
        assert set(trades) == set(allowed)
        assert int(r["低于均线期数"]) == hits and int(r["成交笔数"]) == len(trades)
        cash = 10000.
        units = fees = high_w = dd = all_dd = 0.
        peak = 10000.
        for d in days[days.index(start):]:
            if d in trades:
                t = trades[d]
                amount = 10000 / n * allowed[d]
                if kind == "同支出均摊_事后":
                    amount *= hits / n
                assert abs(float(t["含费支出元"]) - amount) < 1e-7
                qty = float(t["买入份额"])
                px = float(quotes[d][phase])
                assert float(t["单价"]) == px
                fee = qty * px / 2000
                assert abs(fee - float(t["佣金元"])) < 1e-7
                cash -= qty * px + fee
                assert abs(cash - float(t["银行余额元"])) < 1e-7 and cash > -1e-7
                units += qty
                fees += fee
            mv = units * float(quotes[d]["close"])
            equity = cash + mv
            peak = max(peak, equity)
            high_w = max(high_w, mv / (90000 + equity))
            dd = max(dd, (peak - equity) / peak)
            all_dd = max(all_dd, (peak - equity) / (90000 + peak))
        profit = equity - 10000
        assert high_w < .2
        amounts = {"盈亏元": profit, "累计支出元": 10000 - cash, "佣金元": fees}
        ratios = {"银行预算回报_pct": profit / 100, "总账户回报_pct": profit / 1000,
                  "银行预算最大回撤_pct": dd * 100, "总账户最大回撤_pct": all_dd * 100,
                  "最高收盘仓位_pct": high_w * 100}
        assert all(abs(float(r[k]) - v) < 1e-4 for k, v in amounts.items())
        assert all(abs(float(r[k]) - v) < 1e-6 for k, v in ratios.items())
    print("核对通过：全部计划观察点、成交及 36 组结果。")


if __name__ == "__main__":
    main()
