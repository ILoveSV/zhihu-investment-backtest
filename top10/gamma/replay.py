"""两位作者的公开规则和静态代理。Python 3.9+，只读所附 CSV。"""
import csv
from bisect import bisect_left
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import fmean

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = ROOT / "baseline"
FEE = 0.0005
YEAR, COMMON, END = "2025-12-26", "2026-06-12", "2026-12-25"
EQUITY, BOND, CONSUMER = "sh510300", "sh511360", "sz159928"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def save(filename, rows):
    with (HERE / filename).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def bars(ticker):
    rows = read(DATA / "quotes" / (ticker + ".csv"))
    prices = {r["date"]: {key: float(r[key]) for key in ("open", "close")} for r in rows}
    assert len(prices) == len(rows) and list(prices) == sorted(prices)
    return prices


codes = {EQUITY, BOND, CONSUMER}
quotes = {c: bars(c) for c in sorted(codes)}
calendar = list(quotes[EQUITY])
index = bars("csi300_price_index")
index_days = list(index)
dividends = defaultdict(list)
for row in read(DATA / "cash_dividends.csv"):
    if row["code"] in codes:
        dividends[row["ex"]].append((row["code"], float(row["cash"]), row["pay"]))
for row in read(DATA / "splits.csv"):
    assert not (row["code"] in codes and YEAR <= row["date"] <= END)
for table in (ROOT / "audit" / "halts.csv", DATA / "additional_halts.csv"):
    assert not any(r["ticker"] in codes and YEAR <= r["date"] <= END for r in read(table))


def schedule(start):
    """每月与起始日同日，向后顺延至交易日。"""
    start_date = date.fromisoformat(start)
    result = []
    for i in range(13):
        dy, month = divmod(start_date.month - 1 + i, 12)
        anchor = start_date.replace(year=start_date.year + dy, month=month + 1).isoformat()
        if anchor > END:
            break
        k = bisect_left(calendar, anchor)
        if k < len(calendar) and calendar[k] <= END:
            result.append(calendar[k])
    assert len(result) == len(set(result))
    return result


def signal(day, length):
    k = bisect_left(index_days, day)
    assert k >= length and index_days[k - 1] == calendar[calendar.index(day) - 1]
    before = index_days[k - length:k]
    avg = fmean(index[d]["close"] for d in before)
    close = index[before[-1]]["close"]
    return before[-1], close, avg, close / avg - 1


def run(start, phase, label, capital, purchases, rotate=()):
    """purchases[日期][代码] 为含费预算。rotate 每次卖出初始债券份额的 1/3。"""
    cash = high = capital
    dd = fees = 0.0
    peak_day = draw_start = draw_end = start
    due, units = defaultdict(float), defaultdict(float)
    logs = []
    third = None
    for d in calendar[calendar.index(start):calendar.index(END) + 1]:
        cash += due.pop(d, 0)
        for code, amount, pay in dividends[d]:
            if units.get(code, 0):
                assert pay > d
                due[pay] += amount * units[code]
        orders = dict(purchases.get(d, {}))
        if d in rotate:
            sold = min(third, units[BOND])
            p = quotes[BOND][d][phase]
            earned = sold * p * (1 - FEE)
            cash += earned
            units[BOND] -= sold
            fees += sold * p * FEE
            orders[EQUITY] = earned
            logs.append([d, BOND, -sold, p, sold * p * FEE, cash])
        for code, budget in orders.items():
            p = quotes[code][d][phase]
            assert p > 0 and -1e-8 < budget <= cash + 1e-8
            bought = budget / (p * (1 + FEE))
            units[code] += bought
            cash -= budget
            fees += bought * p * FEE
            if code == BOND:
                third = bought / 3
            logs.append([d, code, bought, p, bought * p * FEE, cash])
        assert cash >= -1e-8 and min(units.values()) >= -1e-9
        value = cash + sum(due.values()) + sum(n * quotes[c][d]["close"] for c, n in units.items())
        if value > high:
            peak_day, high = d, value
        if 1 - value / high > dd:
            dd = 1 - value / high
            draw_start, draw_end = peak_day, d
    assert not any(due.values()) and all(k in calendar and start <= k <= END for k in purchases)
    sums = dict(方案=label, 起始日=start, 结束日=END, 成交价=phase,
                初始预算元=capital, 期末权益元=round(value, 4), 净收益率_pct=round(100 * (value / capital - 1), 6),
                最大回撤_pct=round(100 * dd, 6), 累计佣金元=round(fees, 4), 期末现金元=round(max(0, cash), 4),
                峰值日=draw_start, 谷值日=draw_end)
    audit = [dict(方案=label, 起始日=start, 成交价=phase, 日期=d, 代码=c, 成交份额=round(n, 9),
                  单价=p, 佣金元=round(f, 6), 余额元=round(max(0, rest), 6)) for d, c, n, p, f, rest in logs]
    return sums, audit


def main():
    monthly, static, quarter, signals, trades = [], [], [], [], []
    archived = {(r["start"], r["fill"], r["scenario"]): r for r in read(DATA / "renshen_entry_results.csv")
                if r["lookback"] == "250"}
    for start in (YEAR, COMMON):
        dates = schedule(start)
        cash = 2000 * len(dates)
        assert len(dates) == (12 if start == YEAR else 7)
        lows = []
        for d in dates:
            prev, close, avg, rel = signal(d, 250)
            low = rel < 0
            assert all((signal(d, n)[3] < 0) == low for n in (240, 252))
            lows.append(low)
            signals.append(dict(起始日=start, 交易日=d, 观察日=prev, 沪深300收盘=close, 均线250=round(avg, 6),
                                偏离_pct=round(rel * 100, 6), 是否加投=int(low),
                                低档元=1500 if low else 1000, 高档元=2000 if low else 1000))
        # 观察信号与交易严格分开。事后均摊只用于分解，不作为事前可执行策略。
        flows = {f"固定{amt}": [amt] * len(dates) for amt in (1000, 1500, 2000)}
        for amt in (1500, 2000):
            flow = [amt if flag else 1000 for flag in lows]
            flows[f"线下{amt}"] = flow
            flows[f"均摊{amt}档_事后归因"] = [fmean(flow)] * len(dates)
        for phase in ("open", "close"):
            for label, flow in flows.items():
                purchases = {d: {EQUITY: amt} for d, amt in zip(dates, flow)}
                row, logs = run(start, phase, label, cash, purchases)
                assert len(logs) == len(dates)
                row.update(累计投入元=round(sum(flow), 2), 月数=len(flow))
                monthly.append(row)
                trades.extend(logs)

            # 对照 2025/10/17 分批示例。新增同节奏现金留存，原包相关两行只用于校验。
            entry_gap = signal(start, 250)[3]
            for label, scenario in (("十月示例_债券待投", "rule"), ("一次投入", "lump"), ("十月示例_现金待投", "cash")):
                if entry_gap <= .1 or scenario == "lump":
                    order = {start: {EQUITY: cash}}
                    rotate = []
                elif scenario == "rule":
                    order = {start: {EQUITY: cash / 4, BOND: .75 * cash}}
                    rotate = dates[3::3]
                else:
                    order = {d: {EQUITY: cash / 4} for d in dates[::3]}
                    rotate = []
                row, logs = run(start, phase, label, cash, order, rotate)
                if scenario != "cash":
                    source = archived[start, phase, scenario]
                    assert abs(row["净收益率_pct"] - float(source["return_pct"])) < 1e-6
                    assert abs(row["最大回撤_pct"] - float(source["mdd_pct"])) < 1e-6
                quarter.append(row)
                trades.extend(logs)

            # 旧文的风格映射为本项目静态代理。只建仓一次。
            portfolios = {
                "三类代理": {BOND: .3, EQUITY: .35, CONSUMER: .35},
                "取消消费倾斜": {BOND: .3, EQUITY: .7},
            }
            for label, weights in portfolios.items():
                assert abs(sum(weights.values()) - 1) < 1e-10
                purchases = {start: {k: 100000 * v for k, v in weights.items()}}
                row, logs = run(start, phase, label, 100000, purchases)
                row.update(配置=" + ".join(f"{k} {v:.0%}" for k, v in weights.items()))
                static.append(row)
                trades.extend(logs)
    for filename, rows in (("monthly.csv", monthly), ("signals.csv", signals), ("quarter.csv", quarter),
                           ("shen.csv", static), ("orders.csv", trades)):
        save(filename, rows)
    print(f"已复算月投 {len(monthly)}、分季 {len(quarter)}、静态代理 {len(static)} 组，记录 {len(trades)} 笔。")


if __name__ == "__main__":
    main()
