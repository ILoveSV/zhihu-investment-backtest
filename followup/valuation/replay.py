"""Rebuild PE percentiles and the pause/resume scenario without any network calls."""
import bisect
import csv
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FUNDS = ROOT.parent.parent / 'top10' / 'beta'
START, MID, END = '2025-12-26', '2026-06-12', '2026-12-25'
FRONT = {'020011': .015, '161725': .010, '110011': .015}
CASES = ('固定月投', '每日观察', '仅扣款日观察', '滞后两日')
STOPS = ['>60暂停', '>80卖出提示', '<50恢复']


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def save(path, columns, rows):
    with (ROOT / path).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(columns.split())
        w.writerows(rows)


def lower_bound(d):
    dt = date.fromisoformat(d)
    try:
        return dt.replace(year=dt.year-10).isoformat()
    except ValueError:  # use Feb 28 when no Feb 29 exists in the target year
        return dt.replace(year=dt.year-10, day=28).isoformat()


def percentiles():
    days, values, expanding, ranks, checks = [], [], [], {}, 0
    for row in read(ROOT / 'csi300.csv'):
        d = row['date']
        assert not days or d > days[-1]
        y = float(row['earnings_yield_pct'])
        # The source rounds 100 / PE(TTM) to four decimal places in percent.
        pe100 = round(10000/y)
        assert abs(10000/pe100-y) <= .00005001
        assert 10000/(y+.00005) > pe100-.5 and 10000/(y-.00005) < pe100+.5
        days.append(d)
        values.append(pe100)
        bisect.insort(expanding, pe100)
        i = bisect.bisect_left(expanding, pe100)
        j = bisect.bisect_right(expanding, pe100)
        if row['published_expanding_pct']:
            checks += 1
            assert abs((i+j)*50/len(expanding)-float(row['published_expanding_pct'])) <= .00501
        if d < '2022-09-01':
            continue
        start_idx = bisect.bisect_left(days, lower_bound(d))
        sample = sorted(values[start_idx:])
        below = bisect.bisect_left(sample, pe100)
        equal = bisect.bisect_right(sample, pe100) - below
        pct = (below + equal/2)*100/len(sample)
        ranks[d] = (pe100/100, days[start_idx], len(sample), below, equal, pct)
    assert (len(days), checks) == (3700, 3641) and days[-1] == END
    assert ranks[END][2] == 2429 and abs(ranks[END][-1]-46.99) < .00501
    return list(ranks), ranks


def transition(allowed, pct):
    if pct > 60:
        return False
    if pct < 50:
        return True
    return allowed


def daily_signals(calendar, ranks):
    allowed = True
    state, rows, events = {}, [], []
    flags = None
    for i, d in enumerate(calendar):
        pe, left, n, below, equal, pct = ranks[d]
        current = (pct > 60, pct > 80, pct < 50)
        eligible = transition(allowed, pct)
        notes = []
        if flags is not None:
            for label, old, new in zip(STOPS, flags, current):
                if new and not old:
                    notes.append(label if label == STOPS[1] or eligible != allowed else label[:3]+'再进入')
        state[d] = eligible
        if d >= '2025-08-20':
            following = calendar[i+1] if d != END else ''
            rows.append([d, following, f'{pe:.2f}', left, n, below, equal, f'{pct:.6f}',
                         int(current[0]), int(current[1]), int(current[2]), int(eligible)])
            if notes:
                events.append([d, following, f'{pe:.2f}', f'{pct:.6f}', '、'.join(notes),
                               '可投' if eligible else '暂停', int(eligible != allowed)])
        flags, allowed = current, eligible
    save('percentiles.csv', '估值日 次交易日 PE_TTM 窗内首日 样本数 较低天数 相同天数 十年分位% 高于60 高于80 低于50 允许新投', rows)
    save('events.csv', '估值日 次交易日 PE_TTM 十年分位% 进入区间 新投状态 状态改变', events)
    return state


def get_nav(calendar):
    funds = {code: {} for code in FRONT}
    for r in read(FUNDS/'fund_nav.csv'):
        f, d = r['code'], r['date']
        assert d not in funds[f]
        funds[f][d] = (float(r['unit_nav']), float(r['cash_per_unit'] or 0), r['subscription'])
    assert all(list(funds[f]) == [d for d in calendar if d >= START] for f in funds)
    return funds


def plan(start, days, funds, shift):
    anchor = date.fromisoformat(start)
    scheduled = {}
    for k in range(12 if start == START else 7):
        years, month = divmod(anchor.month - 1 + k, 12)
        due = (date(anchor.year + years, month + 1, anchor.day) + timedelta(days=shift)).isoformat()
        execution = next(d for d in days if d >= due and
                         all(funds[f][d][2] in ('开放申购', '限制大额申购') for f in funds))
        assert execution not in scheduled
        scheduled[execution] = due
    return scheduled


def simulate(start, calendar, ranks, state, funds, mode, shift, multiplier):
    days = [d for d in calendar if d >= start]
    schedule = plan(start, days, funds, shift)
    cash = initial = peak = 3000 * len(schedule)
    worst = fees = 0.
    units = dict.fromkeys(FRONT, 0.)
    booked, orders, daily = [], [], []
    allowed = True
    for d in days:
        for code in funds:
            price, dividend, _ = funds[code][d]
            if dividend:
                units[code] *= 1 + dividend / price
        if d in schedule:
            obs = calendar[calendar.index(d) - (2 if mode == '滞后两日' else 1)]
            pe, *_, pct = ranks[obs]
            assert obs < d
            if mode == '仅扣款日观察':
                allowed = transition(allowed, pct)
            elif mode != '固定月投':
                allowed = state[obs]
            if allowed:
                for c, rate in FRONT.items():
                    net = 1000 / (1 + rate*multiplier)
                    units[c] += net / funds[c][d][0]
                    fees += 1000 - net
                booked.append(d)
                cash -= 3000
            orders.append([start, mode, schedule[d], d, obs, f'{pe:.2f}', f'{pct:.6f}',
                           int(pct > 80), 3000 if allowed else 0, cash])
        value = cash + sum(units[c] * funds[c][d][0] for c in FRONT)
        peak = max(peak, value)
        worst = max(worst, 1 - value/peak)
        daily.append([start, mode, d, cash, f'{value:.6f}', f'{value/initial:.10f}'])
    assert cash == initial - 3000*len(booked) and cash >= 0
    result = [start, END, mode, shift, multiplier, len(schedule), len(booked), initial, cash,
              f'{fees:.6f}', f'{value:.6f}', f'{value-initial:.6f}', f'{100*(value/initial-1):.8f}',
              f'{100*worst:.8f}']
    return result, orders, daily


def main():
    calendar, ranks = percentiles()
    state = daily_signals(calendar, ranks)
    funds = get_nav(calendar)
    reference = {(r['起始'], int(r['日期偏移天数']), float(r['原费率乘数'])): r
                 for r in read(FUNDS/'results.csv') if r['方案'] == '三基金定投'}
    results, orders, daily = [], [], []
    inputs = []
    for origin in (START, MID):
        offsets = (5, 10, 15, 20) if origin == START else (5, 10)
        inputs.extend((origin, 0, scale) for scale in (.1, 1., 0.))
        inputs.extend((origin, offset, .1) for offset in offsets)
    assert set(inputs) == set(reference)
    for start, shift, fees in inputs:
        for mode in CASES:
            row, trades, values = simulate(start, calendar, ranks, state, funds, mode, shift, fees)
            if mode == '固定月投':
                ref = reference[start, shift, fees]
                for number, field in zip(row[-3:], ('盈亏元', '收益%', '最大回撤%')):
                    assert abs(float(number)-float(ref[field])) < 1e-5
                fixed = float(row[-2])
            results.append(row + [f'{float(row[-2])-fixed:.8f}'])
            if shift == 0 and fees == .1:
                orders.extend(trades)
                daily.extend(values)
    save('results.csv', '起始 期末 方案 计划日偏移天数 原费率乘数 计划期数 成交期数 初始元 期末现金元 申购费元 期末资产元 盈亏元 收益% 最大回撤% 较固定月投差百分点', results)
    save('orders.csv', '起始 方案 计划日 申购判断日 使用估值日 PE_TTM 十年分位% 高于80 实际申购元 剩余现金元', orders)
    save('daily.csv', '起始 方案 日期 现金元 总资产元 账户净值', daily)
    assert len(results) == 48 and len(orders) == 76
    assert not state['2026-09-24'] and state['2026-09-28']
    assert [r[3] for r in orders if r[1] == '每日观察' and r[-2]] == [
        '2026-10-26', '2026-11-26', '2026-10-12', '2026-11-12', '2026-12-14']
    assert sum(ranks[d][-1] > 80 for d in calendar if d >= START) == 43
    print(f'OK: {len(results)} cases, {len(orders)} payment decisions, {len(daily)} daily account records.')


if __name__ == '__main__':
    main()
