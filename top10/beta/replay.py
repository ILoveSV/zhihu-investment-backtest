"""Xue's three named funds, monthly example only. Source and assumptions in README."""
import csv
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CODES = ('020011', '161725', '110011')
RATES = dict(zip(CODES, (.015, .010, .015)))
END = '2026-12-25'
WINDOWS = {'2025-12-26': 12, '2026-06-12': 7}
BASKETS = {'三基金定投': CODES, '三基金一次投入': CODES,
           '国泰沪深300定投': CODES[:1], '招商中证白酒定投': CODES[1:2], '易方达优质精选定投': CODES[2:]}


def read_funds():
    tape = {c: {} for c in CODES}
    with (ROOT / 'fund_nav.csv').open(encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            c, d = r['code'], r['date']
            assert d not in tape[c]
            price, cash = float(r['unit_nav']), float(r['cash_per_unit'] or 0)
            assert price > 0 and cash >= 0
            if tape[c]:
                previous = tape[c][next(reversed(tape[c]))][0]
                # Published daily changes are in percent rounded to two decimals.
                assert abs(((price + cash) / previous - 1)*100 - float(r['return_pct'])) <= .00501
            tape[c][d] = (price, cash, r['subscription'])
    days = list(tape[CODES[0]])
    assert len(days) == 242 and days == sorted(days)
    assert days[0] == min(WINDOWS) and days[-1] == END
    assert all(list(tape[c]) == days for c in CODES)
    assert [(c, d, tape[c][d][1]) for c in CODES for d in days if tape[c][d][1]] == [
        ('020011', '2026-01-13', .0321)]
    return tape, days


def planned_dates(start, n, lag, calendar, tape):
    first = date.fromisoformat(start)
    result = {}
    for i in range(n):
        y, m = divmod(first.month - 1 + i, 12)
        due = (date(first.year+y, m+1, first.day) + timedelta(days=lag)).isoformat()
        day = next(d for d in calendar if d >= due and all(
            tape[c][d][2] in ('开放申购', '限制大额申购') for c in CODES))
        assert day not in result
        result[day] = due
    return result


def run(start, n, lag, fees, name, tape, days):
    dates = planned_dates(start, n, lag, days, tape)
    if name == '三基金一次投入':
        dates = {min(dates): dates[min(dates)]}
    allocation = BASKETS[name]
    initial = n * 3000.
    per_fund = initial / len(dates) / len(allocation)
    peak = cash = initial
    units = defaultdict(float)
    drawdown = paid = 0.
    ledger, values = [], []
    for d in days:
        if d < start:
            continue
        for c in allocation:
            nav, dividend, _ = tape[c][d]
            if dividend and units[c]:
                reinvest = dividend * units[c]
                units[c] += reinvest / nav
                ledger.append([start, name, '', d, c, '红利再投', f'{nav:.4f}',
                               f'{reinvest:.6f}', '0', f'{reinvest/nav:.8f}'])
            if d in dates:
                net = per_fund / (1 + fees * RATES[c])
                units[c] += net / nav
                cash -= per_fund
                paid += per_fund - net
                ledger.append([start, name, dates[d], d, c, '申购', f'{nav:.4f}',
                               f'{per_fund:.6f}', f'{per_fund-net:.6f}', f'{net/nav:.8f}'])
        wealth = cash + sum(units[c] * tape[c][d][0] for c in allocation)
        assert cash >= -1e-8 and wealth > 0
        peak = max(peak, wealth)
        drawdown = max(drawdown, 1 - wealth / peak)
        values.append([start, name, d, f'{cash:.2f}', f'{wealth:.6f}', f'{wealth/initial:.10f}'])
    assert abs(cash) < 1e-8
    return [start, END, name, lag, fees, len(dates), min(dates), max(dates),
            int(initial), f'{paid:.6f}', f'{wealth:.6f}', f'{wealth-initial:.6f}',
            f'{(wealth/initial-1)*100:.8f}', f'{drawdown*100:.8f}'], ledger, values


def write(filename, columns, rows):
    with (ROOT / filename).open('w', encoding='utf-8-sig', newline='') as f:
        out = csv.writer(f, lineterminator='\n')
        out.writerow(columns.split())
        out.writerows(rows)


def main():
    tape, days = read_funds()
    stats, orders, values = [], [], []
    for start, n in WINDOWS.items():
        offsets = (5, 10, 15, 20) if n == 12 else (5, 10)
        for delay, multiplier in [(0, .1), (0, 1.), (0, 0.)] + [(days_late, .1) for days_late in offsets]:
            group = []
            for name in BASKETS:
                result, trades, nav = run(start, n, delay, multiplier, name, tape, days)
                stats.append(result)
                group.append(float(result[-2]))
                if delay == 0 and multiplier == .1:
                    orders.extend(trades)
                    values.extend(nav)
            # No minimum charge. Equal monthly tranches must match the mean of the three legs.
            assert abs(group[0] - sum(group[2:])/3) < 1e-7
    write('results.csv', '起始 期末 方案 日期偏移天数 原费率乘数 期数 首笔 末笔 本金元 申购费元 期末元 盈亏元 收益% 最大回撤%', stats)
    write('orders.csv', '起始 方案 计划日期 净值日 基金代码 动作 份额净值 含费金额元 申购费元 增加份额', orders)
    write('daily.csv', '起始 方案 净值日 待投入现金元 资产合计元 账户净值', values)
    print(f'OK: {len(tape)*len(days)} fund NAVs, {len(stats)} cases, {len(orders)} main transactions.')


if __name__ == '__main__':
    main()
