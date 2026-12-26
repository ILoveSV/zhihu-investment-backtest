"""可选更新。分别从本地 Dot 档案提取逐期表，或下载公开的 021000 日净值。"""
import argparse
import csv
import json
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
BODY = HERE.parents[1] / "dot记录/知乎投资研究_逐帖正文.md"
URL = ("https://api.fund.eastmoney.com/f10/lsjz?fundCode=021000&pageIndex={}"
       "&pageSize=20&startDate=2026-06-01&endDate=2026-12-25")


def write(path, headers, data):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(headers)
        w.writerows(data)


def parse(text):
    section = text.split("### 宁宁｜纳指智能定投", 1)[1].split("\n### ", 1)[0]
    rows = []
    for line in section.splitlines():
        if not re.match(r"^\|\s*\d+\s*\|", line):
            continue
        n, article, money, fill, notes = (s.strip() for s in line.strip("|").split("|"))
        when, edited, link = re.fullmatch(r"\[([\d-]+ [\d:]+)(（可见编辑）)?\]\((https://zhuanlan.zhihu.com/p/\d+)\)", article).groups()
        day, nav = ("", "") if fill == "待确认" else fill.split(" / ")
        later = re.search(r"第(\d+)期回顾", notes)
        rows.append((n, when, link, int(bool(edited)), later[1] if later else "", money, day, nav, notes))
    assert [int(r[0]) for r in rows] == list(range(1, 30)) and rows[-1][6] == ""
    return rows


def history():
    rows = []
    for page in range(1, 20):
        raw = subprocess.check_output(["curl", "-fsSL", "--retry", "2", "--max-time", "20",
                                       "-e", "https://fundf10.eastmoney.com/", URL.format(page)])
        doc = json.loads(raw.decode("utf-8-sig"))
        assert doc["ErrCode"] == 0 and doc["PageIndex"] == page
        for r in doc["Data"]["LSJZList"]:
            rows.append([r[k] for k in ("FSRQ", "DWJZ", "LJJZ", "SGZT", "SHZT")])
        if len(rows) >= doc["TotalCount"]:
            break
    assert len(rows) == doc["TotalCount"] == len(set(r[0] for r in rows))
    return sorted(r for r in rows if "2026-06-01" <= r[0] <= "2026-12-24")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--posts", type=Path, help="将当前 Dot 正文表解析到指定 CSV")
    parser.add_argument("--nav", type=Path, help="获取公开日净值并保存到指定 CSV")
    args = parser.parse_args()
    if args.posts:
        write(args.posts, ["期号", "可见时间", "原帖", "可见编辑", "回顾出处期号", "按披露金额", "归档申购日", "归档净值", "证据限定"],
              parse(BODY.read_text(encoding="utf-8")))
    if args.nav:
        write(args.nav, ["日期", "单位净值", "累计净值", "申购状态", "赎回状态"], history())
