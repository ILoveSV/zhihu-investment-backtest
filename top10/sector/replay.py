"""沈同学的企业持仓方向。静态情景，仅读取仓库 CSV。"""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
START, END = "2026-06-16", "2026-12-25"
BUDGET, FEE = 100000., .0005
SPLIT, EX, PAY = "2026-07-03", "2026-09-09", "2026-09-14"
BENCH = "sh510300"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write(name, rows):
    with (HERE / name).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def models():
    rows = read(HERE / "weights.csv")
    assert len(rows) == 8 and sum(int(r["占企业持仓_pct"]) for r in rows) == 100
    result = {}
    for label, military in (("原比例", .5), ("八类等权", .5), ("制造全军工", 1.), ("制造全机器人", 0.)):
        mix = {}
        for r in rows:
            weight = 1 / 8 if label == "八类等权" else float(r["占企业持仓_pct"]) / 100
            if r["第二代理"]:
                shares = {r["主代理"]: military, r["第二代理"]: 1 - military}
            else:
                shares = {r["主代理"]: 1.}
            mix[r["企业方向"]] = {c: weight * w for c, w in shares.items() if w}
        result[label] = mix
    result["沪深300ETF"] = {"沪深300ETF": {BENCH: 1.}}
    return result


def market(codes):
    quotes = {}
    for code in sorted(codes):
        rows = read(ROOT / "baseline/quotes" / (code + ".csv"))
        quotes[code] = {r["date"]: {p: float(r[p]) for p in ("open", "close")}
                        for r in rows if START <= r["date"] <= END}
    days = sorted(quotes[BENCH])
    assert days[0] == START and days[-1] == END
    assert all(sorted(q) == days for q in quotes.values())
    assert all(p > 0 for bars in quotes.values() for q in bars.values() for p in q.values())
    actions = {r["代码"]: r for r in read(ROOT / "actions/fund_actions.csv")}
    for c in codes:
        expected_dividend = f"{EX}/0.8000/{PAY}" if c == "sh512400" else ""
        expected_split = "2026-07-02/1:2.0000" if c == "sh512480" else ""
        assert actions[c]["除息日/每10份元/发放日"] == expected_dividend
        assert actions[c]["拆分折算日/旧份额比新份额"] == expected_split
    assert days[days.index("2026-07-02") + 1] == SPLIT
    assert any(r["code"] == "sh512480" and r["date"] == SPLIT and float(r["new_per_old"]) == 2
               for r in read(ROOT / "baseline/splits.csv"))
    for path in ("baseline/additional_halts.csv", "audit/halts.csv"):
        assert not any(r["date"] == START and r["ticker"] in codes for r in read(ROOT / path))
    return days, quotes


def run(label, mix, phase, days, quotes):
    key = dict(情景=label, 成交价=phase)
    weights = {c: w for basket in mix.values() for c, w in basket.items()}
    assert abs(sum(weights.values()) - 1) < 1e-12
    cost = {c: BUDGET * w / (1 + FEE) for c, w in weights.items()}
    bought = {c: cost[c] / quotes[c][START][phase] for c in weights}
    units = bought.copy()
    cash = due = maxdd = 0.
    peak = BUDGET
    date_peak = start_dd = end_dd = START
    daily, positions, attribution = [], [], []
    for d in days:
        if d == SPLIT and "sh512480" in units:
            units["sh512480"] *= 2
        if d == EX:
            due = units.get("sh512400", 0.) * .08
        if d == PAY:
            cash, due = due, 0.
        mv = sum(n * quotes[c][d]["close"] for c, n in units.items())
        equity = mv + cash + due
        if equity > peak:
            peak, date_peak = equity, d
        if 1 - equity / peak > maxdd:
            maxdd, start_dd, end_dd = 1 - equity / peak, date_peak, d
        daily.append(dict(key, 日期=d, 市值元=round(mv, 6), 应收红利元=round(due, 6),
                          现金元=round(cash, 6), 收盘权益元=round(equity, 6)))
    for sector, basket in mix.items():
        profit = 0.
        allocation = sum(basket.values())
        for c, w in basket.items():
            income = cash if c == "sh512400" else 0.
            price_end = quotes[c][END]["close"]
            pnl = price_end * units[c] + income - BUDGET * w
            profit += pnl
            positions.append(dict(key, 企业方向=sector, 代码=c, 权重_pct=round(100*w, 6),
                                  买入价=quotes[c][START][phase], 初始份额=round(bought[c], 9),
                                  买入费用元=round(cost[c] * FEE, 8), 期末价=price_end,
                                  期末份额=round(units[c], 9), 现金红利元=round(income, 8),
                                  净盈亏元=round(pnl, 8)))
        attribution.append(dict(key, 企业方向=sector, 权重_pct=round(100*allocation, 6),
                                方向净收益_pct=round(100*profit/(BUDGET * allocation), 8),
                                净盈亏元=round(profit, 8), 收益贡献百分点=round(100*profit/BUDGET, 8)))
    net = 100 * (equity / BUDGET - 1)
    assert abs(sum(row["收益贡献百分点"] for row in attribution) - net) < 1e-7
    result = dict(key, 起始日=START, 结束日=END, 交易日数=len(days), 期末权益元=round(equity, 6),
                  净收益_pct=round(net, 8), 最大回撤_pct=round(maxdd*100, 8),
                  峰值日=start_dd, 谷值日=end_dd)
    return result, attribution, positions, daily


def main():
    cases = models()
    days, quotes = market({c for case in cases.values() for sector in case.values() for c in sector})
    outputs = [[], [], [], []]
    for phase in ("open", "close"):
        for label, case in cases.items():
            row, *detail = run(label, case, phase, days, quotes)
            outputs[0].append(row)
            for bucket, rows in zip(outputs[1:], detail):
                bucket.extend(rows)
    even = {(r["成交价"], r["企业方向"]): r["收益贡献百分点"]
            for r in outputs[1] if r["情景"] == "八类等权"}
    for row in outputs[1]:
        reference = even.get((row["成交价"], row["企业方向"]))
        row["与等权的贡献差百分点"] = "" if reference is None else round(row["收益贡献百分点"] - reference, 8)
    for filename, rows in zip(("results.csv", "attribution.csv", "positions.csv", "daily.csv"), outputs):
        write(filename, rows)
        print(filename, len(rows))


if __name__ == "__main__":
    main()
