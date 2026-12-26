"""Compare the archived model with documented opening and closing suspensions."""
import csv
import re
from check import (BUCKETS, DATES, HALTS, LABELS, OUT, START, market_data, signals,
                   simulate, verify, write)


def load_halts():
    found = {}
    prior = set()
    with (OUT / 'halts.csv').open(encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            k = r['date'], r['ticker'], r['phase']
            assert k not in found and k[0] in DATES and k[2] in ('open', 'close')
            assert r['window'] == ('开市至10:30' if k[2] == 'open' else '盘中至收市')
            assert re.fullmatch(r'https://pdf\.dfcfw\.com/pdf/H2_AN\d+_1\.pdf', r['source'])
            assert re.fullmatch('[0-9a-f]{64}', r['sha256'])
            if r['prior'] == '1':
                prior.add(k)
            found[k] = r['source']
    assert prior == HALTS and len(found) == 142
    return found


def main():
    docs = load_halts()
    books, _, _, exact = signals()
    quotes = market_data(books)
    results, rejected, ledger, daily, conflicts = [], [], [], [], []
    for key, book in books.items():
        for phase in ('open', 'close'):
            scenarios = [('base', book, HALTS), ('strict', book, set(docs)),
                         ('delay_one', {d: book[y] for d, y in zip(DATES, BUCKETS) if y in book}, set(docs))]
            if key in ('sany', 'allweather') and phase == 'open':
                scenarios.append(('current_mark', book, set(docs)))
            if key == 'sany':
                scenarios.append(('same_start', {START: book[START]}, set(docs)))
            if key == 'allweather':
                scenarios.append(('exact', {d: t for d, t in book.items() if d in exact}, set(docs)))
                if phase == 'open':
                    for code in ('sz159509', 'sh513310', 'sh513100', 'sz161226'):
                        relevant = {k for k in docs if k[1] == code}
                        scenarios.append(('only_' + code, book, HALTS | relevant))
            for label, schedule, halts in scenarios:
                mark = 'base' if label in ('base', 'current_mark') else 'prior_mark'
                stats, orders, nav, actions = simulate(schedule, phase, quotes, mark, halts)
                assert not any((d, c, phase) in halts for d, c, side in orders)
                skips = [a for a in actions if a[2] == '跳过下单']
                if label == 'base':
                    verify(key, phase, book, stats, orders, nav)
                    reference = stats[0]
                    for (d, c, side), numbers in sorted(orders.items()):
                        if (d, c, phase) in docs:
                            conflicts.append([LABELS[key], phase, d, c, side,
                                              f'{numbers[0]:.3f}', f'{numbers[2]:.12f}', docs[d, c, phase]])
                if label in ('strict', 'delay_one', 'same_start'):
                    for d, c, _, _, _, amount in skips:
                        rejected.append([LABELS[key], phase, label, d, c, amount, docs[d, c, phase]])
                    for (d, c, side), numbers in sorted(orders.items()):
                        ledger.append([LABELS[key], phase, label, d, c, side, *[f'{n:.12f}' for n in numbers]])
                    for d, numbers in nav.items():
                        daily.append([LABELS[key], phase, label, d, *[f'{n:.12f}' for n in numbers]])
                mean_cash = sum(values[1] / values[0] for values in nav.values()) / len(nav)
                results.append([LABELS[key], phase, label, len(schedule), len(orders), len(skips),
                                f'{stats[0]:.8f}', f'{stats[0]-reference:.8f}', f'{stats[1]:.8f}',
                                stats[2], f'{stats[3]:.6f}', f'{mean_cash * 100:.6f}'])
    write('halts_results.csv', '样本 成交价 情景 目标日数 成交笔数 跳过笔数 收益% 较原包差百分点 最大回撤% 成交日数 双边换手% 日均收盘现金占比%', results)
    write('halts_conflicts.csv', '样本 成交价 日期 标的 方向 原成交价 原成交额 公告', conflicts)
    write('halts_blocked.csv', '样本 成交价 情景 日期 标的 目标差额 公告', rejected)
    write('halts_orders.csv', '样本 成交价 情景 日期 标的 方向 价格 份额 成交额 费用', ledger)
    write('halts_nav.csv', '样本 成交价 情景 日期 收盘净值 现金 买入额 卖出额 应收红利', daily)
    print(f'OK: {len(docs)} suspension windows, {len(results)} comparisons, {len(ledger)} fills.')


if __name__ == '__main__':
    main()
