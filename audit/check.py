"""Read only the supplied CSVs. Rebuild common-window signals, fills and NAV independently."""
import csv
import re
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parent
DATA = OUT.parent / 'baseline'
START, END, FEE = '2026-06-12', '2026-12-25', 0.0005
LABELS = dict(white='宜昌白云飞', sany='三羊开泰442', allweather='ETF策略研究',
              sany_fixed='三羊40/40/20', allweather_fixed='ETF首期持有', CSI300_ETF='沪深300ETF')
WHITE = dict(zip('ABCDEFGHIJKLMNOPQ', (
    'sh588000 sz159915 sz159949 sz159967 sh510500 sh512100 sh510300 sh510050 '
    'sz159781 sz159901 sh588200 sh518880 sz159981 sh563300 sz162411 sz164824 sz159985'
).split()))
SANY = ['sh510310', 'sh513500', 'sh511090']
# The original scripts also hard-code these dates outside the halt and split CSVs.
HALTS = {(f'2026-12-{d}', 'sh513500', 'open') for d in [11, 18, 21, 22, 23, 24, 25]}
HALTS |= {('2026-12-25', c, 'open') for c in ('sh513100', 'sz159509')}
HALTS |= {(f'2026-12-{d}', 'sh513100', 'close') for d in [17, 24]}
SPLITS = {('2026-07-21', 'sh588200'): 3.}
DIVIDENDS = defaultdict(list)


def read(filename):
    with (DATA / filename).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write(filename, headers, rows):
    with (OUT / filename).open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(headers.split())
        writer.writerows(rows)


def indexed(rows, key):
    result = {row[key]: row for row in rows}
    assert len(result) == len(rows), f'duplicate {key}'
    return result


def near(x, y, tol=1e-10):
    assert abs(float(x) - float(y)) < tol, (x, y)


CAL = list(indexed(read('quotes/sh510300.csv'), 'date'))
assert CAL == sorted(CAL)
DATES = CAL[CAL.index(START):CAL.index(END)+1]
BUCKETS = CAL[CAL.index(START)-1:CAL.index(END)]
PREV = dict(zip(DATES, BUCKETS))
assert len(DATES) == 134
for row in read('additional_halts.csv'):
    HALTS.add((row['date'], row['ticker'], row['phase']))
for row in read('splits.csv'):
    SPLITS[row['date'], row['code']] = float(row['new_per_old'])
for row in read('cash_dividends.csv'):
    DIVIDENDS[row['ex']].append((row['code'], float(row['cash']), row['pay']))


def signals():
    events = {k: {} for k in LABELS}
    white = indexed(read('white_signals.csv'), 'date')
    etf = indexed(read('allweather_sources.csv'), 'date')
    weights = defaultdict(dict)
    for row in read('allweather_weights.csv'):
        d, c = row['date'], row['ticker']
        assert c not in weights[d] and row['url'] == etf[d]['url']
        weights[d][c] = row
    coverage, noid, edited, exact = [], set(), set(), set()
    for d, execution in zip(BUCKETS, DATES):
        r = white.get(d, {})
        tag = r.get('tag', '')
        aid = r.get('article_id', '')
        url = 'https://zhuanlan.zhihu.com/p/' + aid if aid else ''
        ok = bool(tag and tag != '?')
        if ok:
            assert tag == '-' or re.fullmatch(r'[A-Q]\d+( [A-Q]\d+)*', tag), tag
            w = {WHITE[t[0]]: int(t[1:])/100 for t in tag.split() if t != '-'}
            assert tag == '-' or len(w) == len(tag.split())
            events['white'][execution] = w
            if not aid:
                noid.add(execution)
            if r['state'] == 'E':
                edited.add(('white', execution))
        coverage.append([LABELS['white'], execution, d, r.get('time', ''), int(ok),
                         r.get('state', ''), tag or '缺行', url])
        r = etf.get(d, {})
        diff = ''
        ok = False
        if r:
            total, cash, shown = (float(r[k]) for k in ('reported_total', 'reported_cash', 'reported_invested'))
            near(total, cash + shown, .005)
            vals = {c: float(a['published_market_value']) for c, a in weights[d].items()}
            subtotal = sum(vals.values())
            near(subtotal, r['transcribed_invested'], .005)
            diff = f'{subtotal-shown:+.2f}'
            ok = bool(vals) and abs(subtotal - shown) <= .002 * total
            assert ok == (r['status'] == 'usable')
            if ok:
                t = {c: v / subtotal * (1 - cash / total) for c, v in vals.items()}
                for c in t:
                    near(t[c], weights[d][c]['strict_target_weight'])
                events['allweather'][execution] = t
                if abs(subtotal - shown) < .005:
                    exact.add(execution)
        coverage.append([LABELS['allweather'], execution, d, r.get('time', ''), int(ok),
                         r.get('status', '缺行'), diff, r.get('url', '')])
    weekly = read('sany_sources.csv')
    first = max(r['visible_date'] for r in weekly if r['next_trading_day'] <= START)
    for row in weekly:
        d = row['visible_date']
        assert CAL[bisect_right(CAL, d)] == row['next_trading_day']
        if d < first or d >= END:
            continue
        execution = max(START, row['next_trading_day'])
        assert row['residual_missing_or_512550'] == 'C' and execution not in events['sany']
        weights_pct = [float(row[k]) for k in ('e_funds_CSI300_pct', 'bosera_SP500_pct', 'CGB30y_pct')]
        events['sany'][execution] = {c: v/max(100., sum(weights_pct)) for c, v in zip(SANY, weights_pct)}
        if row['publication_or_edit'] == 'E':
            edited.add(('sany', execution))
        coverage.append([LABELS['sany'], execution, d, row['time'], 1, row['publication_or_edit'],
                         '#' + row['edition'], row['url']])
    events['sany_fixed'][START] = dict(zip(SANY, [.4, .4, .2]))
    events['allweather_fixed'][START] = events['allweather'][START]
    events['CSI300_ETF'][START] = {'sh510300': 1.}
    for book in events.values():
        for weights_day in book.values():
            assert sum(weights_day.values()) <= 1 + 1e-10
            assert all(v > 0 for v in weights_day.values())
    write('signals.csv', '样本 基准执行日 信号日期或缺行日期 时分 纳入 信号状态 信号标签或ETF转录减披露金额元 原帖', coverage)
    return events, noid, edited, exact


def market_data(events):
    tickers = {c for book in events.values() for t in book.values() for c in t}
    quote = {}
    for c in sorted(tickers):
        tape = indexed(read(f'quotes/{c}.csv'), 'date')
        for d in BUCKETS + [END]:
            b = tape[d]
            op, high, low, cl = [float(b[k]) for k in ('open', 'high', 'low', 'close')]
            assert 0 < low <= min(op, cl) <= max(op, cl) <= high
            # No flat sessions in these instruments and this window. No high/low rule needed.
            assert high > low, (c, d)
            quote[d, c] = {'open': op, 'close': cl}
    return quote


def simulate(book, phase, quotes, variant, halts=HALTS, fee=FEE):
    units, due = defaultdict(float), defaultdict(float)
    cash = peak = 1.
    loss = turnover = 0.
    orders, nav, actions = {}, {}, []
    active = 0
    for d in DATES:
        cash += due.pop(d, 0.)
        for c, rate, pay in DIVIDENDS[d]:
            if units[c] > 1e-10:
                assert pay > d and pay in DATES
                due[pay] += units[c] * rate
                actions.append((d, c, '除息', f'{rate:g}', pay, f'{units[c] * rate:.10f}'))
        for c in list(units):
            ratio = SPLITS.get((d, c), 1.)
            if ratio != 1 and units[c] > 1e-10:
                actions.append((d, c, '拆分', f'{ratio:g}', '', ''))
                units[c] *= ratio
        target = book.get(d)
        tickers = sorted({c for c in units if units[c] > 1e-12} | set(target or {}))
        blocked = {c for c in tickers if (d, c, phase) in halts}
        if variant == 'skip_513310' and d == '2026-06-25' and phase == 'open':
            blocked.add('sh513310')
        mark = {c: quotes[d, c][phase] for c in tickers}
        if variant == 'prior_mark' and phase == 'open':
            for c in blocked:
                mark[c] = quotes[PREV[d], c]['close'] / SPLITS.get((d, c), 1.)
        wealth = cash + sum(due.values()) + sum(units[c] * mark[c] for c in tickers)
        buys = sells = 0.
        if target is not None:
            deltas = {c: target.get(c, 0.) * wealth - units[c] * mark[c] for c in tickers}
            for c in sorted(blocked):
                if abs(deltas[c]) > 1e-10:
                    actions.append((d, c, '跳过下单', '', '', f'{deltas[c]:.10f}'))
            sales = {c: -n for c, n in deltas.items() if n < -1e-10 and c not in blocked}
            buys_wanted = {c: n for c, n in deltas.items() if n > 1e-10 and c not in blocked}
            sells = sum(sales.values())
            cash += sells * (1 - fee)
            demand = sum(buys_wanted.values())
            ratio = min(1., max(0., cash) / (1 + fee) / demand) if demand else 0.
            buys = demand * ratio
            cash -= buys * (1 + fee)
            for c in sorted(set(sales) | set(buys_wanted)):
                gross = sales[c] if c in sales else buys_wanted[c] * ratio
                if gross <= 1e-10:
                    continue
                side = 'sell' if c in sales else 'buy'
                size = gross / mark[c]
                units[c] += size * (-1 if side == 'sell' else 1)
                assert units[c] >= -1e-10
                orders[d, c, side] = (mark[c], size, gross, gross * fee)
        assert cash >= -1e-10
        total = cash + sum(due.values()) + sum(units[c] * quotes[d, c]['close'] for c in tickers)
        nav[d] = (total, cash, buys, sells, sum(due.values()))
        peak = max(peak, total)
        loss = max(loss, 1 - total / peak)
        active += (buys + sells > 1e-10)
        turnover += (buys + sells) / wealth
    stats = ((total - 1) * 100, loss * 100, active, turnover * 100)
    return stats, orders, nav, actions


def verify(key, phase, book, stats, orders, nav):
    stem = f'{key}_{START}_{phase}'
    saved = indexed(read(stem + '_nav.csv'), 'date')
    assert list(saved) == DATES
    for d, r in saved.items():
        assert r['signal_date'] == (PREV[d] if d in book else '')
        for k, x in zip(('nav', 'cash', 'buys', 'sells', 'dividend_receivables'), nav[d]):
            near(r[k], x)
    fills = read(stem + '_orders.csv')
    assert len(fills) == len(orders)
    seen = set()
    for r in fills:
        fields = r['date'], r['ticker'], r['side']
        assert fields not in seen and r['signal_bucket'] == PREV[r['date']]
        seen.add(fields)
        for k, x in zip(('price', 'units', 'gross', 'cost'), orders[fields]):
            near(r[k], x)
    [base] = [r for r in read('audit_results.csv')
              if r['account'] == key and r['price'] == phase and r['start'] == START and float(r['fee_bp']) == 5]
    for k, x in zip(('return_pct', 'mdd_pct', 'trades', 'turnover_pct'), stats):
        near(base[k], x, 1e-8)
    assert base['end'] == END


def main():
    events, noid, edited, exact = signals()
    quotes = market_data(events)
    output, special = [], []
    checked = fills = 0
    for key, book in events.items():
        variants = {'base': book}
        if key == 'white':
            variants['linked'] = {d: t for d, t in book.items() if d not in noid}
        if key in ('white', 'sany'):
            variants['skip_edits'] = {d: t for d, t in book.items() if (key, d) not in edited}
        if key == 'sany':
            variants['same_start'] = {START: book[START]}
        if key == 'allweather':
            variants['exact'] = {d: t for d, t in book.items() if d in exact}
            variants['skip_513310'] = book
        if key in ('sany', 'allweather'):
            variants['prior_mark'] = book
        variants['delay_one'] = {d: book[y] for d, y in zip(DATES, BUCKETS) if y in book}
        for phase in ['open', 'close']:
            for variant, schedule in variants.items():
                if phase == 'close' and variant in ('skip_513310', 'prior_mark'):
                    continue
                stats, orders, nav, actions = simulate(schedule, phase, quotes, variant)
                if variant == 'base':
                    verify(key, phase, book, stats, orders, nav)
                    checked += len(nav)
                    fills += len(orders)
                    special.extend([[LABELS[key], phase, *a] for a in actions])
                    base_return = stats[0]
                output.append([LABELS[key], phase, variant, len(schedule), len(orders),
                               f'{stats[0]:.8f}', f'{stats[0]-base_return:.8f}', f'{stats[1]:.8f}',
                               stats[2], f'{stats[3]:.6f}'])
    write('scenarios.csv', '样本 成交价 情景 目标日数 成交笔数 收益% 较该样本原口径差百分点 最大回撤% 成交日数 双边换手%', output)
    write('events.csv', '样本 成交价 日期 标的 事件 每份现金或拆分倍数 到账日 应收红利或被阻委托金额', special)
    print(f'OK: {checked} account-days, {fills} fills, {len(output)} scenarios, {len(quotes)//(len(DATES)+1)} instruments screened.')


if __name__ == '__main__':
    main()
