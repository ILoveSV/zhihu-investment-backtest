"""独立按首日预算、基金价格和公司行动重建每日净值及八类收益分解。"""
import csv
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def group(name):
    result = defaultdict(list)
    for r in read(HERE / name):
        result[r["情景"], r["成交价"]].append(r)
    return result


def main():
    results = group("results.csv")
    pos, attr, daily = group("positions.csv"), group("attribution.csv"), group("daily.csv")
    assert len(results) == 10 and pos.keys() == attr.keys() == daily.keys() == results.keys()
    codes = {r["代码"] for basket in pos.values() for r in basket}
    bars = {c: {r["date"]: r for r in read(ROOT / "baseline/quotes" / f"{c}.csv")} for c in codes}
    dates = sorted(d for d in bars["sh510300"] if "2026-06-16" <= d <= "2026-12-25")
    assert len(dates) == 132
    for k, single in results.items():
        name, phase = k
        summary, = single
        assert [r["日期"] for r in daily[k]] == dates
        assert abs(sum(float(r["权重_pct"]) for r in pos[k]) - 100) < 1e-8
        held, sectors = {}, defaultdict(float)
        for r in pos[k]:
            c = r["代码"]
            px = float(bars[c][dates[0]][phase])
            allocation = 1000 * float(r["权重_pct"])
            held[c] = allocation / 1.0005 / px
            assert abs(held[c] - float(r["初始份额"])) < 1e-7
            split = 2 if c == "sh512480" else 1
            assert abs(split * held[c] - float(r["期末份额"])) < 1e-7
            payout = .08 if c == "sh512400" else 0
            gain = (float(bars[c][dates[-1]]["close"]) * split + payout) * held[c] - allocation
            assert abs(gain - float(r["净盈亏元"])) < 1e-6
            sectors[r["企业方向"]] += gain
        assert len(sectors) == len(attr[k]) == (1 if name == "沪深300ETF" else 8)
        assert all(abs(sectors[r["企业方向"]] / 1000 - float(r["收益贡献百分点"])) < 1e-7 for r in attr[k])
        peak, dd = 100000., 0.
        for row in daily[k]:
            d = row["日期"]
            mv = sum(n * float(bars[c][d]["close"]) * (2 if c == "sh512480" and d > "2026-07-02" else 1)
                     for c, n in held.items())
            payout = held.get("sh512400", 0) * .08 if d >= "2026-09-09" else 0
            cash = payout if d >= "2026-09-14" else 0
            equity = mv + payout
            for field, expected in (("收盘权益元", equity), ("市值元", mv),
                                    ("现金元", cash), ("应收红利元", payout - cash)):
                assert abs(expected - float(row[field])) < 1e-5
            peak = max(peak, equity)
            dd = max(dd, (peak - equity) / peak)
        assert abs(100 * dd - float(summary["最大回撤_pct"])) < 1e-7
        assert abs(sum(sectors.values()) / 1000 - float(summary["净收益_pct"])) < 1e-7
        if name != "沪深300ETF":
            delta = float(summary["净收益_pct"]) - float(results["八类等权", phase][0]["净收益_pct"])
            assert abs(sum(float(r["与等权的贡献差百分点"]) for r in attr[k]) - delta) < 1e-7
    print("10 组核对通过，逐日检查持仓、应收、现金、收益、回撤与相对贡献。")


if __name__ == "__main__":
    main()
