"""宁宁的 021000 代理回放，只读本目录快照。--dot 另核对本地 Dot 抽取结果。"""
import argparse
import csv
import re
from collections import Counter, namedtuple
from decimal import Decimal as D

from collect import BODY, HERE, parse, write

END = "2026-12-24"
BUDGET = D("750.45")
Order = namedtuple("Order", "n day amount")
Result = namedtuple("Result", "cost value control gain active_return control_return")
POST, DAY, BUY = "按期均分", "按不同日期均分", "仅按正额期均分"


def read(name):
    with (HERE / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def limit(day):
    # 021000 I 类限额，见 README 的南方基金公告。7 月 9 日只调整 A 和 C。
    return 5000 if day < "2026-06-18" else 1000 if day < "2026-07-21" else 200


def schedule(posts, data):
    eligible = [r["日期"] for r in data if r["申购状态"] in ("开放申购", "限制大额申购")]
    nav = {r["日期"]: D(r["单位净值"]) for r in data}
    assert len(data) == len(nav) == 142 and list(nav) == sorted(nav)
    assert max(nav) == END and nav[END] == D("2.1558")
    assert all(r["单位净值"] == r["累计净值"] and D(r["单位净值"]) > 0 for r in data)
    assert set(nav) - set(eligible) == {"2026-07-03", "2026-09-07", "2026-11-26"}
    assert [int(r["期号"]) for r in posts] == list(range(1, 30))
    old, first, later, theory, log = [], [], [], [], []
    for r in posts:
        n, when, day = int(r["期号"]), r["可见时间"][:10], r["归档申购日"]
        amount = D(r["按披露金额"])
        nxt = [d for d in eligible if d > when]
        if n == 29:
            assert when == END and not nxt and not day and amount == D("71.30")
            continue
        assert when < day and nav[day] == D(r["归档净值"]) and amount >= 0
        raw = re.search(r"理论金额([0-9.]+)", r["证据限定"])
        old.append(Order(n, day, amount))
        theory.append(Order(n, day, D(raw[1]) if raw else amount))
        first.append(Order(n, nxt[0], amount))
        later.append(Order(n, nxt[1], amount))
        log.append([n, when, amount, day, nav[day], "可申购" if day in eligible else "暂停申购",
                    nxt[0], nav[nxt[0]], nxt[1], nav[nxt[1]], limit(nxt[0])])
    assert [(a.n, a.day, b.day) for a, b in zip(old, first) if a != b] == [(3, "2026-07-03", "2026-07-06")]
    assert [x.n for x in old if x.amount == 0] == [25]
    assert [x.n for x in first if x.day == "2026-07-24"] == [6, 7]
    assert len(set(o.day for o in first)) == 27
    assert sum(o.amount for o in first) == BUDGET
    write(HERE / "dates.csv", ["期号", "可见日期", "调整额元", "归档日", "归档净值", "归档日状态",
          "下一开放日", "下一开放日净值", "再迟一开放日", "再迟一日净值", "下一开放日限额元"], log)
    return nav, old, first, later, theory


def compare(orders, basis, nav, attribution=None):
    """事后控制同一总投入。按日均分时同日多笔合为一次，零信号日也在内。"""
    by_day = Counter()
    for o in orders:
        by_day[o.day] += o.amount
    if basis == DAY:
        orders = [Order("", d, a) for d, a in by_day.items()]
    elif basis == BUY:
        orders = [o for o in orders if o.amount]
    cost = sum(by_day.values())
    equal = cost / len(orders)
    assert abs(equal * len(orders) - cost) < D("1e-20") and cost == sum(o.amount for o in orders)
    for d, count in Counter(o.day for o in orders).items():
        assert max(by_day[d], equal * count) <= limit(d)
    active = fixed = gain = D(0)
    for o in orders:
        ratio = nav[END] / nav[o.day]
        delta = (o.amount - equal) * (ratio - 1)
        active += o.amount * ratio
        fixed += equal * ratio
        gain += delta
        if attribution is not None:
            attribution.append((o.n, o.day, o.amount, equal, ratio, delta))
    assert abs(active - fixed - gain) < D("1e-20")
    return Result(cost, active, fixed, gain, 100 * (active / cost - 1), 100 * (fixed / cost - 1))


def fmt(v):
    return f"{v:.8f}"


def rounded(v):
    return f"{v:.2f}"


def replay(dot):
    posts = read("posts.csv")
    if dot:
        now = parse(BODY.read_text(encoding="utf-8"))
        assert [list(r.values()) for r in posts] == [list(map(str, row)) for row in now], "Dot 表已变动，请另核版本"
    nav, old, first, later, theory = schedule(posts, read("nav.csv"))
    edits = {int(r["期号"]) for r in posts if r["可见编辑"] == "1"}
    retro = {int(r["期号"]) for r in posts if r["回顾出处期号"]}
    assert retro == {10, 11, 12, 13, 27} and len(edits) == 15

    def clean(items, excluded):
        return [o for o in items if o.n not in excluded]

    strict = clean(first, retro | edits)
    cases = {"归档": old, "归档理论额": theory, "顺延": first, "再迟一开放日": later,
             "停申不补": clean(first, {3}), "剔回顾": clean(first, retro),
             "剔可见编辑": clean(first, edits), "两类均剔": strict, "两类均剔再迟一开放日": clean(later, retro | edits)}
    summary, attribution, results = [], [], {}
    for label, orders in cases.items():
        for basis in [POST, DAY, BUY]:
            details = [] if label in ("归档", "顺延") and basis == POST else None
            r = results[label, basis] = compare(orders, basis, nav, details)
            count = len(orders) if basis == POST else len({o.day for o in orders}) if basis == DAY else sum(o.amount > 0 for o in orders)
            summary.append([label, basis, len(orders), sum(o.amount > 0 for o in orders), count, r.cost,
                            *map(fmt, [r.value, r.control, r.active_return, r.control_return, r.gain,
                                       r.active_return - r.control_return, r.gain / r.cost * BUDGET])])
            if details:
                attribution.extend([label, n, d, a, fmt(b), fmt(100 * (ratio - 1)), fmt(delta)]
                                   for n, d, a, b, ratio, delta in details)
                if label == "归档":
                    groups = Counter()
                    for _, d, _, _, _, delta in details:
                        groups[0 if d < "2026-08" else 1 if d < "2026-12" else 2] += delta
                    assert [rounded(groups[i]) for i in range(3)] == ["4.53", "-4.45", "0.99"]
    dot_r = results["归档", POST]
    assert list(map(rounded, (dot_r.value, dot_r.active_return, dot_r.control_return, dot_r.gain))) == ["729.02", "-2.86", "-3.00", "1.07"]
    assert f"{100 * dot_r.gain / dot_r.value:.3f}" == "0.146" and rounded(100 * dot_r.gain / 1736) == "0.06"
    assert results["归档理论额", POST].cost == D("759.35") and rounded(results["归档理论额", POST].active_return) == "-2.84"
    assert rounded(results["顺延", POST].value) == "728.91" and rounded(results["顺延", DAY].gain) == "1.65"
    assert len(strict) == 10 and rounded(results["两类均剔", POST].gain) == "0.19"
    assert rounded(results["两类均剔再迟一开放日", POST].gain) == "-0.01"
    assert len(summary) == 27 and len(attribution) == 56
    write(HERE / "summary.csv", ["情景", "同投入对照", "保留期数", "正额期数", "对照等分数", "双方各投入元",
          "调节期末元", "均分期末元", "调节收益率%", "均分收益率%", "期末差元", "收益差百分点", "等比例折算至750.45元的差元"], summary)
    write(HERE / "attribution.csv", ["情景", "期号", "日期", "调节额元", "均分额元", "单笔收益率%", "差额贡献元"], attribution)
    loo = []
    for label in ["顺延", "两类均剔"]:
        orders = cases[label]
        for d in sorted({o.day for o in orders}):
            keep = [o for o in orders if o.day != d]
            r = compare(keep, POST, nav)
            loo.append([label, d, len(keep), r.cost, fmt(r.gain), fmt(r.active_return - r.control_return)])
    assert len(loo) == 37 and [(r[0], r[1]) for r in loo if D(r[4]) <= 0] == [("两类均剔", "2026-12-18")]
    write(HERE / "omit.csv", ["原情景", "同时去掉的日期", "余下期数", "双方各投入元", "期末差元", "收益差百分点"], loo)
    print(f"已核 29 期、{len(nav)} 条净值，28 个申购时点，输出 {len(summary)} 组比较、{len(attribution)} 行归因、{len(loo)} 组逐日剔除。")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dot", action="store_true", help="另对照当前本地 Dot 逐帖表")
    replay(p.parse_args().dot)
