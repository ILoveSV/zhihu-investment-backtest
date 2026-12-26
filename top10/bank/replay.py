"""奥特之父 2026-04-07 银行定投想法。默认仅用仓库内 CSV 离线复算。"""
import argparse
import csv
import json
from bisect import bisect_left
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIRST, END = "2025-10-09", "2026-12-25"
STARTS = ("2026-04-08", "2026-06-12")
SLEEVE, TOTAL, FEE = D(10000), D(100000), D(".0005")


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write(name, rows):
    with (HERE / name).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def rebuild(folder):
    """可选，使用下载的两份行情 JSON 重建价格文件，不读取账户信息。"""
    sina = json.loads((folder / "sh512800.json").read_text(encoding="utf-8"))
    tencent = json.loads((folder / "tbank.json").read_text(encoding="utf-8"))["data"]["sh512800"]["day"]
    a = {r["day"]: (D(r["open"]), D(r["close"])) for r in sina if FIRST <= r["day"] <= END}
    b = {day: (D(op), D(cl)) for day, op, cl, *_ in tencent if FIRST <= day <= END}
    assert a == b and len(a) == 298
    write("prices.csv", [dict(date=d, open=a[d][0], close=a[d][1]) for d in sorted(a)])


def prices():
    rows = read(HERE / "prices.csv")
    days = [r["date"] for r in rows]
    assert len(days) == 298 and days == sorted(set(days)) and days[0] == FIRST and days[-1] == END
    assert days[120] == STARTS[0] and days[119] == "2026-04-07"
    bars = {r["date"]: {k: D(r[k]) for k in ("open", "close")} for r in rows}
    assert all(q["open"] > 0 and q["close"] > 0 for q in bars.values())
    original = read(ROOT / "baseline/quotes/sh512800.csv")
    assert len(original) == 261
    for r in original:
        assert all(bars[r["date"]][k] == D(r[k]) for k in ("open", "close"))
    cal = read(ROOT / "baseline/quotes/csi300_price_index.csv")
    assert [r["date"] for r in cal if FIRST <= r["date"] <= END] == days
    for file in ("audit/halts.csv", "baseline/additional_halts.csv"):
        assert not any(r["ticker"] == "sh512800" and STARTS[0] <= r["date"] <= END for r in read(ROOT / file))
    return days, bars


def schedule(start, mode, days, bars):
    first, last = date.fromisoformat(start), date.fromisoformat(END)
    if mode == "每周":
        anchors = [first + timedelta(days=i) for i in range(0, (last - first).days + 1, 7)]
    else:
        shift = 7 if mode == "每月延一周" else 0
        anchors = [first.replace(month=m) + timedelta(days=shift) for m in range(first.month, 13)]
    # 节假日导致两个计划同日执行时合并成一笔，保留两份预算。
    result = []
    for a in anchors:
        i = bisect_left(days, a.isoformat())
        assert 120 <= i < len(days)
        signal = days[i - 1]
        recent = sum(bars[d]["close"] for d in days[i - 120:i])
        prior = bars[signal]["close"]
        assert start <= days[i] <= END and signal < days[i]
        result.append(dict(起始日=start, 节奏=mode, 计划日=a.isoformat(), 执行日=days[i],
                           观察日=signal, 前收盘=prior, 均线120=round(recent / 120, 8),
                           触发=int(prior * 120 < recent), 每次预算元=round(SLEEVE / len(anchors), 6)))
    return result


def simulate(start, mode, phase, kind, signals, days, bars):
    n = len(signals)
    yes = sum(r["触发"] for r in signals)
    triggers = Counter(r["执行日"] for r in signals if kind != "低于均线" or r["触发"])
    per_order = SLEEVE / n
    if kind == "同支出均摊_事后":
        per_order *= D(yes) / n
    key = dict(起始日=start, 节奏=mode, 成交价=phase, 方案=kind)
    units = paid = costs = peak_w = maxdd = total_dd = D(0)
    peak = SLEEVE
    logs = []
    for d in days[days.index(start):]:
        if triggers[d] and per_order:
            p = bars[d][phase]
            budget = triggers[d] * per_order
            before_fee = budget / (1 + FEE)
            units += before_fee / p
            costs += budget - before_fee
            paid += budget
            assert paid <= SLEEVE + D("1e-12")
            logs.append(dict(key, 日期=d, 合并期数=triggers[d], 单价=p, 含费支出元=round(budget, 8),
                             买入份额=round(before_fee / p, 10), 佣金元=round(budget - before_fee, 8),
                             银行余额元=round(max(0, SLEEVE - paid), 8)))
        mv = units * bars[d]["close"]
        equity = SLEEVE - paid + mv
        peak = max(peak, equity)
        peak_w = max(peak_w, mv / (TOTAL - SLEEVE + equity))
        maxdd = max(maxdd, 1 - equity / peak)
        total_dd = max(total_dd, 1 - (TOTAL - SLEEVE + equity) / (TOTAL - SLEEVE + peak))
    expected = SLEEVE if kind == "每期都投" else SLEEVE * yes / n
    assert abs(paid - expected) < D("1e-12") and peak_w < D(".2")
    gain = equity - SLEEVE
    row = dict(key, 结束日=END, 计划期数=n, 低于均线期数=yes, 成交笔数=len(logs),
               累计支出元=round(paid, 4), 佣金元=round(costs, 4), 盈亏元=round(gain, 4),
               银行预算回报_pct=round(gain / SLEEVE * 100, 6), 总账户回报_pct=round(gain / TOTAL * 100, 6),
               银行预算最大回撤_pct=round(maxdd * 100, 6), 总账户最大回撤_pct=round(total_dd * 100, 6),
               最高收盘仓位_pct=round(peak_w * 100, 6))
    return row, logs


def calculate():
    days, bars = prices()
    rows, signals, logs = [], [], []
    for start in STARTS:
        for mode in ("每月", "每月延一周", "每周"):
            points = schedule(start, mode, days, bars)
            signals.extend(points)
            for phase in ("open", "close"):
                for kind in ("低于均线", "每期都投", "同支出均摊_事后"):
                    row, orders = simulate(start, mode, phase, kind, points, days, bars)
                    rows.append(row)
                    logs.extend(orders)
    return rows, signals, logs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", type=Path, help="包含 sh512800.json 和 tbank.json 的目录")
    args = parser.parse_args()
    if args.rebuild:
        rebuild(args.rebuild)
    results, observations, trades = calculate()
    write("results.csv", results)
    write("signals.csv", observations)
    write("orders.csv", trades)
    print(f"已生成 {len(results)} 组、{len(observations)} 个计划观察点及 {len(trades)} 笔成交")
