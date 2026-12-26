"""离线核对 Dot 18:50、18:55。只读取原始行情、两份旧结果与逐轮台账。"""
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path
from statistics import fmean
import argparse
import csv
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = ROOT / "baseline"
OLD = ROOT / "top10/gamma"
YEAR, HALF, END = "2025-12-26", "2026-06-12", "2026-12-25"
INDEX, STOCK, CONSUMER = "csi300_price_index", "sh510300", "sz159928"
SHORT, POLICY = "sh511360", "sh511520"
FEE = .0005
DOT, LEGACY, TRIM = "窗首及后续月初", "起点同日顺延", "月初去末期"
PLAN = ("固定1000", "线下1500", "线下2000", "均摊1500档_事后归因", "均摊2000档_事后归因")


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def save(name, rows):
    with (HERE / name).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(name, len(rows))


def load(c):
    rows = read(BASE / "quotes" / (c + ".csv"))
    q = {r["date"]: {p: float(r[p]) for p in ("open", "close")} for r in rows}
    assert len(rows) == len(q) and sorted(q) == list(q)
    return q


quotes = {c: load(c) for c in (INDEX, STOCK, CONSUMER, SHORT, POLICY)}
calendar = [d for d in quotes[STOCK] if YEAR <= d <= END]
i_days = list(quotes[INDEX])
events = [r for r in read(BASE / "cash_dividends.csv")
          if r["code"] in quotes and YEAR <= r["ex"] <= END]
assert len(events) == 1 and events[0]["code"] == STOCK
EX, PAY, DIV = events[0]["ex"], events[0]["pay"], float(events[0]["cash"])
assert (EX, PAY, DIV) == ("2026-01-19", "2026-01-27", .123)
assert all([d for d in bars if YEAR <= d <= END] == calendar for bars in quotes.values())
assert not any(r["code"] in quotes and YEAR <= r["date"] <= END for r in read(BASE / "splits.csv"))
for path in (BASE / "additional_halts.csv", ROOT / "audit/halts.csv"):
    assert not any(r["ticker"] in quotes and YEAR <= r["date"] <= END for r in read(path))


def schedule(start, day):
    """首期始终为窗口首日，后续按日号顺延，超出期末的不扣。"""
    months = sorted({d[:7] for d in calendar if d[:7] > start[:7]})
    dates = [start]
    for month in months:
        i = bisect_left(calendar, f"{month}-{day:02d}")
        if i < len(calendar):
            assert calendar[i][:7] == month
            dates.append(calendar[i])
    return dates


def observe(d):
    i = bisect_left(i_days, d)
    assert i >= 250 and i_days[i - 1] < d
    prev = i_days[i - 1]
    close = quotes[INDEX][prev]["close"]
    mean = fmean(quotes[INDEX][x]["close"] for x in i_days[i-250:i])
    return prev, close, mean, close < mean


def stats(start, phase, capital, purchases):
    """各次预算均含佣金。除息日按已持有份额计应收，发放后现金留存。"""
    costs = fees = pending = paid = draw = 0.
    high = capital
    held = defaultdict(float)
    for day in calendar[calendar.index(start):]:
        if day == EX:
            pending = held[STOCK] * DIV
        if day == PAY:
            paid, pending = pending, 0.
        for c, amount in purchases.get(day, {}).items():
            net = amount / (1 + FEE)
            held[c] += net / quotes[c][day][phase]
            costs += amount
            fees += amount - net
        assert costs <= capital + 1e-7
        market = sum(sh * quotes[c][day]["close"] for c, sh in held.items())
        equity = capital - costs + pending + paid + market
        high = max(high, equity)
        draw = max(draw, 1 - equity / high)
    assert not pending
    return dict(预算元=capital, 支出元=round(costs, 6), 佣金元=round(fees, 6), 分红元=round(paid, 6),
                盈亏元=round(equity - capital, 6), 收益_pct=round(100*(equity / capital - 1), 8),
                最大回撤_pct=round(100*draw, 8))


def one_calendar(start, dates, phase):
    flags = [observe(d)[3] for d in dates]
    assert len(set(dates)) == len(flags) and dates == sorted(dates)
    flows = {PLAN[0]: [1000] * len(dates)}
    for i, amt in enumerate((1500, 2000), 1):
        values = [amt if below else 1000 for below in flags]
        flows[PLAN[i]] = values
        flows[PLAN[i+2]] = [fmean(values)] * len(dates)
    return {label: stats(start, phase, 2000 * len(dates),
                         {d: {STOCK: v} for d, v in zip(dates, amounts)})
            for label, amounts in flows.items()}


def monthly():
    results, signals, sensitivity, bridge = [], [], [], []
    for start in (YEAR, HALF):
        schedules = {DOT: schedule(start, 1), LEGACY: schedule(start, int(start[-2:]))}
        if start == YEAR:
            schedules[TRIM] = schedules[DOT][:-1]
        for label, dates in schedules.items():
            for d in dates:
                prev, close, mean, low = observe(d)
                signals.append(dict(起始日=start, 日程=label, 执行日=d, 观察日=prev, 指数前收=close,
                                    均线250=round(mean, 6), 加投=int(low),
                                    开盘价=quotes[STOCK][d]["open"], 收盘价=quotes[STOCK][d]["close"]))
        for phase in ("open", "close"):
            plans = {}
            for label, dates in schedules.items():
                plans[label] = one_calendar(start, dates, phase)
                for name, metrics in plans[label].items():
                    results.append(dict(起始日=start, 日程=label, 成交价=phase, 方案=name,
                                        期数=len(dates), 加投信号数=sum(observe(d)[3] for d in dates), **metrics))
            if start == YEAR:
                for name in PLAN[:3]:
                    old, shifted, dot = [plans[k][name] for k in (LEGACY, TRIM, DOT)]
                    # 先变日号，再多留 2000 元现金，最后用新增的 12 月月初信号扣款。
                    timing = shifted["收益_pct"] - old["收益_pct"]
                    reserve = shifted["盈亏元"] / 260 - shifted["收益_pct"]
                    extra = (dot["盈亏元"] - shifted["盈亏元"]) / 260
                    assert abs(old["收益_pct"] + timing + reserve + extra - dot["收益_pct"]) < 1e-7
                    bridge.append(dict(成交价=phase, 方案=name, 旧口径_pct=old["收益_pct"],
                                       改到月初_pp=round(timing, 8), 预留两千_pp=round(reserve, 8),
                                       末期投入_pp=round(extra, 8), 新口径_pct=dot["收益_pct"]))
            for day in range(1, 26):
                dates = schedule(start, day)
                assert len(dates) == (13 if start == YEAR else 7)
                trial = one_calendar(start, dates, phase)
                values = [trial[name]["收益_pct"] for name in PLAN]
                sensitivity.append(dict(起始日=start, 成交价=phase, 后续月扣款日=day,
                                        加投信号数=sum(observe(d)[3] for d in dates),
                                        固定1000_pct=values[0], 线下1500_pct=values[1], 线下2000_pct=values[2],
                                        同支出均摊1500_pct=values[3], 同支出均摊2000_pct=values[4]))
    return results, signals, bridge, sensitivity


def shen():
    results, starts = [], []
    for phase in ("open", "close"):
        for start in calendar:
            if start > "2026-06-25":
                break
            # 单一品种的持有收益，按线性组合校验权重、分红和佣金。
            r = {c: 100*((quotes[c][END]["close"] + (DIV if c == STOCK and start < EX else 0))
                         / (quotes[c][start][phase] * (1 + FEE)) - 1)
                 for c in (STOCK, CONSUMER, SHORT, POLICY)}
            base = .35 * (r[STOCK] + r[CONSUMER]) + .30 * r[POLICY]
            starts.append(dict(起始日=start, 成交价=phase, 政金债含消费_pct=round(base, 8),
                               消费替换宽基_pp=round(.35*(r[CONSUMER] - r[STOCK]), 8),
                               政金债替换短融_pp=round(.30*(r[POLICY] - r[SHORT]), 8),
                               政金债改固收加_pp=round(.06*(r[STOCK] - r[POLICY]), 8)))
            if start not in (YEAR, HALF):
                continue
            for bond in (POLICY, SHORT):
                for b in (30, 24):
                    for c in (35, 0):
                        weights = {STOCK: 100-b-c, CONSUMER: c, bond: b}
                        row = stats(start, phase, 100000,
                                    {start: {ticker: w*1000 for ticker, w in weights.items() if w}})
                        assert abs(row["收益_pct"] - sum(w*r[t]/100 for t, w in weights.items())) < 1e-7
                        results.append(dict(起始日=start, 成交价=phase, 债券=bond, 债券_pct=b,
                                            宽基_pct=100-b-c, 消费_pct=c, **row))
    return results, starts


def compare(months, static, require_dot):
    source = read(HERE / "dot_reference.csv")
    if require_dot:
        ledger = (ROOT / "dot记录/知乎投资研究_逐轮证据台账.md").read_text(encoding="utf-8")
    def cited(time):
        reference = [float(r["台账开盘_pct"]) for r in source if r["轮次"] == time]
        if require_dot:
            line = next(s for s in ledger.splitlines() if s.startswith(f"| {time} |"))
            assert reference == [-float(x) for x in re.findall(r"(?:亏|−)(\d+\.\d+)%", line)]
        return reference
    m = {(r["起始日"], r["成交价"], r["日程"], r["方案"]): r for r in months}
    s = {(r["起始日"], r["成交价"], r["债券"], r["债券_pct"], r["消费_pct"]): r for r in static}
    # 按台账的叙述顺序逐条读回，统一与未舍入计算值比较。
    observed = []
    for start, order in ((YEAR, (1, 0, 3, 2, 4)), (HALF, (1, 0, 3))):
        for i in order:
            observed.append((start, PLAN[i], m[start, "open", DOT, PLAN[i]]["收益_pct"]))
    config = [(YEAR, 30, 35), (HALF, 30, 35), (YEAR, 24, 35), (HALF, 24, 35),
              (YEAR, 30, 0), (YEAR, 24, 0), (HALF, 30, 0), (HALF, 24, 0)]
    static_obs = [(start, f"政金债{b}% 消费{c}%", s[start, "open", POLICY, b, c]["收益_pct"])
                  for start, b, c in config]
    checks = []
    for time, rows in (("18:50", observed), ("18:55", static_obs)):
        expected = cited(time)
        assert len(rows) == len(expected) == 8
        for (start, name, value), ref in zip(rows, expected):
            assert round(value, 2) == ref, (name, start, value, ref)
            checks.append(dict(轮次=time, 起始日=start, 方案=name, 台账开盘_pct=ref, 复算开盘_pct=value,
                               差值_pp=round(value - ref, 8)))
    assert all((a["轮次"], a["起始日"], a["方案"]) == (b["轮次"], b["起始日"], b["方案"])
               for a, b in zip(source, checks))
    count = 0
    for ref in read(OLD / "monthly.csv"):
        if ref["方案"] in PLAN:
            current = m[ref["起始日"], ref["成交价"], LEGACY, ref["方案"]]
            for key in ("收益", "最大回撤"):
                assert abs(current[key+"_pct"] - float(ref[("净收益率" if key == "收益" else key)+"_pct"])) < 1e-6
            count += 1
    for ref in read(OLD / "shen.csv"):
        current = s[ref["起始日"], ref["成交价"], SHORT, 30, 35 if ref["方案"] == "三类代理" else 0]
        assert abs(current["收益_pct"] - float(ref["净收益率_pct"])) < 1e-6
        assert abs(current["最大回撤_pct"] - float(ref["最大回撤_pct"])) < 1e-6
        count += 1
    assert count == 28
    print("16 项 Dot 舍入值、28 项旧版收益与回撤一致。")
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dot", action="store_true", help="另与当前台账相关原行对照")
    args = parser.parse_args()
    months, observations, bridge, sensitivity = monthly()
    static, starts = shen()
    checks = compare(months, static, args.dot)
    for name, rows in (("checks", checks), ("monthly", months), ("signals", observations),
                       ("bridge", bridge), ("dates", sensitivity), ("shen", static), ("starts", starts)):
        save(name + ".csv", rows)


if __name__ == "__main__":
    main()
