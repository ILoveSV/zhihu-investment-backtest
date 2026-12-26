"""10 万元整手交易情景。仅读取本地 CSV，不导入或执行原包脚本。"""
import argparse
import csv
import re
from collections import defaultdict
from decimal import Decimal as D, ROUND_FLOOR, ROUND_HALF_UP
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "baseline"
AUDIT_HALTS = HERE.parent / "audit" / "halts.csv"
START, END = "2026-06-12", "2026-12-25"
CAPITAL, LOT, RATE = D("100000"), 100, D("0.0005")
METHODS = {"向下": ROUND_FLOOR, "就近": ROUND_HALF_UP}
WHITE = dict(zip("ABCDEFGHIJKLMNOPQ", (
    "sh588000 sz159915 sz159949 sz159967 sh510500 sh512100 sh510300 sh510050 "
    "sz159781 sz159901 sh588200 sh518880 sz159981 sh563300 sz162411 sz164824 sz159985"
).split()))
SANY = ("sh510310", "sh513500", "sh511090")
LABELS = {
    "sany": "三羊开泰442", "white": "宜昌白云飞", "allweather": "ETF策略研究",
    "sany_fixed": "三羊40/40/20", "sany_initial": "三羊第172期不动",
    "allweather_fixed": "ETF策略研究初始组合", "CSI300_ETF": "沪深300ETF",
}


def read(name):
    with (DATA / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def signals(prior):
    """键为下单前最后一个交易日，值保留实际信号日期和目标权重。"""
    white, sany, etf = {}, {}, {}
    for r in read("white_signals.csv"):
        day, tag = r["date"], r["tag"]
        if not prior <= day < END or tag == "?":
            continue
        assert tag == "-" or re.fullmatch(r"[A-Q]\d+( [A-Q]\d+)*", tag)
        white[day] = (day, {WHITE[k]: D(v) / 100 for k, v in re.findall(r"([A-Q])(\d+)", tag)})
    for r in read("sany_sources.csv"):
        day = r["visible_date"]
        if day >= END or r["residual_missing_or_512550"] != "C":
            continue
        values = [D(r[k]) / 100 for k in ("e_funds_CSI300_pct", "bosera_SP500_pct", "CGB30y_pct")]
        denom = max(1, sum(values))
        key = max(prior, day)
        if key not in sany or sany[key][0] < day:
            sany[key] = day, dict(zip(SANY, (v / denom for v in values)))
    # 周末周报以自然日保留，下单时选上一交易日起至当日前的最新一期。
    for r in read("allweather_sources.csv"):
        day = r["date"]
        if prior <= day < END and r["status"] == "usable":
            etf[day] = day, {}
    for r in read("allweather_weights.csv"):
        day = r["date"]
        if day in etf and r["strict_target_weight"]:
            etf[day][1][r["ticker"]] = D(r["strict_target_weight"])
    assert all(w for _, w in etf.values())
    return {
        "sany": sany, "white": white, "allweather": etf,
        "sany_fixed": {prior: (prior, dict(zip(SANY, map(D, ("0.4", "0.4", "0.2")))))},
        "sany_initial": {prior: sany[prior]},
        "allweather_fixed": {prior: etf[prior]},
        "CSI300_ETF": {prior: (prior, {"sh510300": D(1)})},
    }


class Market:
    def __init__(self, audited=False):
        cal = [r["date"] for r in read("quotes/sh510300.csv")]
        assert sorted(set(cal)) == cal
        self.days = cal[cal.index(START) - 1:cal.index(END) + 1]
        self.books = signals(self.days[0])
        self.bars = defaultdict(dict)
        codes = {c for book in self.books.values() for _, weights in book.values() for c in weights}
        for c in sorted(codes):
            for r in read(f"quotes/{c}.csv"):
                d = r["date"]
                if self.days[0] <= d <= END:
                    # 本窗无全天锁价记录。更新样本时另核限制，避免从全天高低价推断开盘成交。
                    if D(r["high"]) == D(r["low"]):
                        raise ValueError(f"{d} {c} 需人工核查锁价交易限制")
                    self.bars[d][c] = {k: D(r[k]) for k in ("open", "close")}
        self.halts = {(r["date"], r["ticker"], r["phase"]) for r in read("additional_halts.csv")}
        # 原包 run_sany.H、run_allweather.known_halts 中另列的限制。
        self.halts.update((f"2026-12-{n}", "sh513500", "open") for n in (11, 18, 21, 22, 23, 24, 25))
        self.halts.update(("2026-12-25", c, "open") for c in ("sh513100", "sz159509"))
        self.halts.update((d, "sh513100", "close") for d in ("2026-12-17", "2026-12-24"))
        if audited:
            for row in read(AUDIT_HALTS):
                assert row["phase"] in {"open", "close"} and row["source"]
                self.halts.add((row["date"], row["ticker"], row["phase"]))
        self.splits, self.dividends = defaultdict(dict), defaultdict(list)
        self.splits["2026-07-21"]["sh588200"] = 3  # 原包 replay_model.S
        for r in read("splits.csv"):
            self.splits[r["date"]][r["code"]] = int(r["new_per_old"])
        for r in read("cash_dividends.csv"):
            self.dividends[r["ex"]].append((r["code"], D(r["cash"]), r["pay"]))


def commission(gross, minimum):
    if not gross:
        return D(0)
    return max(minimum, (gross * RATE).quantize(D(".01"), rounding=ROUND_HALF_UP))


def plan(weights, capital, marks, positions, rounding):
    """仅用上一收盘及生效的除权信息决定方向、顺序和委托量。"""
    assert all(w >= 0 for w in weights.values()) and sum(weights.values()) <= D("1.00000001")
    orders, zeros = [], 0
    for c in sorted(set(weights) | set(positions)):
        price = marks[c]
        assert price > 0
        target = capital * weights.get(c, 0) / (LOT * price)
        units = int(target.to_integral_value(rounding=rounding)) * LOT
        zeros += int(target > 0 and units == 0)
        change = units - positions.get(c, 0)
        if change:
            orders.append((c, change))
    return sorted(orders, key=lambda item: (item[1] > 0, -marks[item[0]], item[0])), zeros


def execute(cash, requested, price, minimum):
    """按现金限制缩小买单，无法买入一手时不收佣。返回有符号成交量。"""
    assert requested % LOT == 0 and price > 0
    units = requested
    if requested > 0:
        units = min(requested, int(cash // (price * LOT)) * LOT)
        while units > 0 and units * price + commission(units * price, minimum) > cash:
            units -= LOT
    fee = commission(abs(units) * price, minimum)
    after = cash - units * price - fee
    assert after >= 0 and 0 <= abs(units) <= abs(requested) and units % LOT == 0
    return after, units, fee


def replay(market, account, phase, method, minimum):
    key = dict(样本=LABELS[account], 成交价=phase, 取整=method, 最低佣金元=minimum)
    book = market.books[account]
    cash = peak = equity = CAPITAL
    fees = drawdown = D(0)
    pos, due = {}, defaultdict(D)
    ledger, orders = [], []
    zeros = 0
    marks = {c: q["close"] for c, q in market.bars[market.days[0]].items()}
    for prev, day in zip(market.days, market.days[1:]):
        paid = due.pop(day, D(0))
        cash += paid
        credited = D(0)
        for c, amount, pay in market.dividends[day]:
            if c in marks:
                marks[c] -= amount
            dividend = pos.get(c, 0) * amount
            credited += dividend
            if pay > day:
                due[pay] += dividend
            else:
                cash += dividend
                paid += dividend
        for c, ratio in market.splits[day].items():
            if c in pos:
                pos[c] *= ratio
            if c in marks:
                marks[c] /= ratio
        assert abs(equity - cash - sum(due.values()) - sum(pos[c] * marks[c] for c in pos)) < D("1e-12")
        latest = max((d for d in book if prev <= d < day), default=None)
        signal, planned = "", []
        if latest:
            signal, weights = book[latest]
            assert signal < day
            planned, rounded_out = plan(weights, equity, marks, pos, METHODS[method])
            zeros += rounded_out
        # 到此才接触当天行情。实际成交受停牌、报价和现金限制，未成部分不递延。
        bars = market.bars[day]
        for c, change in planned:
            px = bars.get(c, {}).get(phase)
            if not px or px <= 0 or (day, c, phase) in market.halts:
                status, units, cost = "停牌或缺价", 0, D(0)
            else:
                cash, units, cost = execute(cash, change, px, minimum)
                status = "足额" if units == change else "资金不足"
            pos[c] = pos.get(c, 0) + units
            assert pos[c] >= 0 and pos[c] % LOT == 0 and cash >= 0
            if not pos[c]:
                del pos[c]
            fees += cost
            orders.append(dict(key, 日期=day, 信号日=signal, 代码=c, 委托份额=change, 成交份额=units,
                               成交单价=px if units else "", 佣金=cost, 余款=cash, 状态=status))
        marks.update({c: q["close"] for c, q in bars.items() if q["close"] > 0})
        market_value = sum(pos[c] * marks[c] for c in pos)
        equity = cash + sum(due.values()) + market_value
        peak = max(peak, equity)
        drawdown = max(drawdown, 1 - equity / peak)
        ledger.append(dict(key, 日期=day, 信号日=signal, 收盘权益=equity, 现金=cash, 证券市值=market_value,
                           应收余额=sum(due.values()), 除息新增=credited, 红利入账=paid, 累计佣金=fees))
    summary = dict(key, 收益率_pct=round(100 * (equity / CAPITAL - 1), 6), 最大回撤_pct=round(100 * drawdown, 6),
                   期末权益元=round(equity, 2), 佣金元=round(fees, 2),
                   成交笔数=sum(bool(r["成交份额"]) for r in orders),
                   受限未成笔数=sum(r["状态"] == "停牌或缺价" for r in orders),
                   现金不足缩减或取消笔数=sum(r["状态"] == "资金不足" for r in orders),
                   目标取为零次数=zeros,
                   日均现金比_pct=round(100 * sum(r["现金"] / r["收盘权益"] for r in ledger) / len(ledger), 4))
    return summary, ledger, orders


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detail", action="store_true", help="另存每日权益及逐笔委托到 lots/details/")
    parser.add_argument("--audited-halts", action="store_true", help="并入 audit/halts.csv，另存带 _audited 后缀的结果")
    args = parser.parse_args()
    market = Market(audited=args.audited_halts)
    suffix = "_audited" if args.audited_halts else ""
    summaries, daily, fills = [], [], []
    for method in METHODS:
        for phase in ("open", "close"):
            for account in LABELS:
                for minimum in (D(0), D(5)):
                    summary, ledger, orders = replay(market, account, phase, method, minimum)
                    summaries.append(summary)
                    if args.detail:
                        daily.extend(ledger)
                        fills.extend(orders)
    write(HERE / f"summary{suffix}.csv", summaries)
    if args.detail:
        folder = HERE / "details"
        folder.mkdir(exist_ok=True)
        write(folder / f"daily{suffix}.csv", daily)
        write(folder / f"orders{suffix}.csv", fills)
    print(f"已计算 {len(summaries)} 组情景，每组 {len(market.days) - 1} 个交易日。")


if __name__ == "__main__":
    main()
