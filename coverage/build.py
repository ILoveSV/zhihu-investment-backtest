"""Join frozen follower observations with source notes, then check two illustration tables."""
import argparse
import csv
import io
from collections import Counter
from decimal import Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "baseline"
END = "2026-12-25"
STARTS = ("2025-12-26", "2026-06-12")
GRADES = dict(A="同窗跟单", B="年度规则", C="举例或对照", D="证据不全", E="待筛查")


def read(name, root=BASE):
    with (root / name).open(encoding="utf-8-sig", newline="") as f:
        data = list(csv.DictReader(f, delimiter="|" if name.endswith(".psv") else ","))
    assert data and all(None not in row and None not in row.values() for row in data), name
    return data


def emit(name, rows, check):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    content = out.getvalue().encode("utf-8-sig")
    file = HERE / name
    if check:
        assert file.read_bytes() == content, f"{name} 与重建结果不一致"
    else:
        file.write_bytes(content)


def unique(rows, key):
    mapping = {r[key]: r for r in rows}
    assert len(mapping) == len(rows) and "" not in mapping
    return mapping


def verify_signals():
    w, a, s = [read(f) for f in ("white_signals.csv", "allweather_sources.csv", "sany_sources.csv")]
    assert (len(w), sum(x["tag"] == "?" for x in w), sum(not x["article_id"] for x in w)) == (237, 1, 24)
    assert (len(a), sum(x["status"] == "usable" for x in a), sum(not x["time"] for x in a)) == (134, 126, 113)
    assert (len(s), sum(x["publication_or_edit"] == "E" for x in s),
            sum(x["residual_missing_or_512550"] == "U" for x in s)) == (52, 19, 9)


def profiles():
    sample = read("public_follower_sample.csv")
    unique(sample, "知乎主页")
    names = unique(sample, "主页名称")
    details = unique(read("notes.psv", HERE), "主页名称")
    extra = unique(read("zhihu.psv", HERE), "主页名称")
    assert len(names) == 53 and names.keys() == details.keys() and extra.keys() <= names.keys()
    assert len(extra) == 4 and all(x["新增知乎链接"].startswith("https://zhuanlan.zhihu.com/p/") for x in extra.values())
    empty = dict.fromkeys(next(iter(extra.values())), "")
    log = (BASE / "知乎投资研究_逐轮证据台账.md").read_text(encoding="utf-8-sig")
    rows, values = [], []
    for i, (name, row) in enumerate(names.items(), 1):
        displayed = row["关注者显示"]
        values.append(D(displayed.replace("万", "").strip()) * (10000 if "万" in displayed else 1))
        note = details[name].copy()
        grade = note.pop("等级")
        link, file = note["底稿中的证据入口"], note["底稿数据文件"]
        anchor = note["底稿定位"]
        assert not file or (BASE / file).is_file(), file
        if anchor != "候选表":
            assert anchor in log and (not link or link in log), name
        else:
            assert not link and not file
        assert note["依据"] and note["限制或下一步"]
        rows.append({"样本序号": i, **row, "证据分级": grade + " " + GRADES[grade],
                     "底稿跟单榜": "是" if grade == "A" else "否",
                     "底稿规则榜": "是" if grade == "B" else "否",
                     **note, **extra.get(name, empty), "主页名称": name})
    assert values == sorted(values, reverse=True)
    comparison = read("同窗基准与回撤.csv")
    for fill in ("open", "close"):
        actual = {r["样本"] for r in comparison if r["成交价"] == fill and r["样本"] in names}
        assert actual == {r["主页名称"] for r in rows if r["底稿跟单榜"] == "是"} and len(actual) == 3
    models = {r["主页名称"]: r["底稿数据文件"] for r in rows if r["底稿规则榜"] == "是"}
    assert models == {"力哥": "lige_value_results.csv", "银行螺丝钉": "bank_valuation_results.csv",
                      "人神共奋": "renshen_entry_results.csv"}
    for file in models.values():
        assert {r.get("fill", r.get("price")) for r in read(file)
                if r["start"] == STARTS[0] and r["end"] == END} == {"open", "close"}
    verify_signals()
    return rows


def panda():
    # Source counts both sides. Contract = 30 grams per lot.
    records = read("pgc30g.csv", HERE)
    assert [r["日期"] for r in records] == [*STARTS, END]
    for r in records:
        lots = D(r["双边成交量kg"]) * 1000 / 60
        assert lots > 0 and lots == int(lots)
        assert D(r["最低"]) <= D(r["双边成交额元"]) / (lots * 60) <= D(r["最高"])
        assert D(r["最低"]) <= D(r["收盘"]) <= D(r["最高"])
        assert r["上金所日报"].count(r["日期"]) == 2
    ref = D(records[-1]["收盘"])
    return [{"起始交易日": r["日期"], "结束交易日": END, "起始收盘元每克": r["收盘"],
             "期末收盘元每克": ref, "起始折合单边手数": D(r["双边成交量kg"]) * 1000 / 60,
             "期末折合单边手数": D(records[-1]["双边成交量kg"]) * 1000 / 60,
             "合约收盘价格变动%": f'{100 * (ref / D(r["收盘"]) - 1):.6f}'} for r in records[:-1]]


def illustrations():
    # Equal per-side fee is in the entry cost. Cash dividend is a receivable on ex-date.
    pairs = {"稳健示例": ("sh510300", "sh510050"), "成长示例": ("sh588000", "sz159783")}
    quotes = {c: unique(read(f"quotes/{c}.csv"), "date") for pair in pairs.values() for c in pair}
    assert not any(r["code"] in quotes and STARTS[0] <= r["date"] <= END for r in read("splits.csv"))
    assert not any(r["ticker"] in quotes and r["date"] in STARTS for r in read("additional_halts.csv"))
    dividends = read("cash_dividends.csv")
    days = sorted(quotes["sh510300"])
    fee = D("0.0005")
    out = []
    for begin in STARTS:
        ds = [d for d in days if begin <= d <= END]
        assert ds[0] == begin and ds[-1] == END
        for phase in ("open", "close"):
            series = {}
            for symbol, prices in quotes.items():
                first = prices[begin]
                assert D(first["volume"]) > 0 and D(first["low"]) < D(first["high"])
                cost = D(first[phase]) * (1 + fee)
                acc = D(0)
                series[symbol] = []
                for d in ds:
                    acc += sum(D(r["cash"]) for r in dividends if r["code"] == symbol and begin < r["ex"] == d)
                    close = D(prices[d]["close"])
                    assert close > 0
                    series[symbol].append((close + acc) / cost)
            # Single-asset returns must agree with two existing reference series.
            for file, test, key, symbol in [
                ("audit_results.csv", lambda r: r["account"] == "CSI300_ETF" and D(r["fee_bp"]) == 5
                 and r["price"] == phase, "return_pct", "sh510300"),
                ("beileye_hold_results.csv", lambda r: r["fill"] == phase, "return_pct", "sz159783"),
            ]:
                ref, = [r for r in read(file) if r["start"] == begin and r["end"] == END and test(r)]
                assert abs(D(ref[key]) - (series[symbol][-1] - 1) * 100) < D("0.000001")
            for phrase, (x, y) in pairs.items():
                for weight in (25, 50, 75):
                    peak, dd = D(1), D(0)
                    for vx, vy in zip(series[x], series[y]):
                        nav = (vx * weight + vy * (100 - weight)) / 100
                        peak = max(peak, nav)
                        dd = max(dd, 1 - nav / peak)
                    out.append({"主题": phrase, "起始日": begin, "结束日": END, "净值日数": len(ds),
                                "建仓价格": phase, "工具一": x, "权重一%": weight, "工具二": y,
                                "权重二%": 100 - weight, "净收益%": f"{100 * (nav - 1):.6f}",
                                "最大回撤%": f"{100 * dd:.6f}"})
    assert len(out) == 24
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只比较已存结果")
    check = parser.parse_args().check
    table = profiles()
    emit("候选证据.csv", table, check)
    emit("熊猫金币合约端点.csv", panda(), check)
    emit("两组宽基示例.csv", illustrations(), check)
    print(len(table), dict(Counter(x["证据分级"] for x in table)), "校验通过")
