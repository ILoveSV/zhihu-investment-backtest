"""Offline exposure controls for the 2026-06-12 strict comparison, Python 3.9+."""
import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
WHITE, ETF, INDEX = '宜昌白云飞', 'ETF策略研究', '沪深300ETF'
START, END, FEE = '2026-06-12', '2026-12-25', 0.0005
TICKER = 'sh510300'
# Label-based proxies only. Cross-border equities included in the broad proxy.
BUCKETS = {
    '货币': {'sh511880'},
    '债券含转债': {'sh511090', 'sh511380', 'sh511520', 'sh551030'},
    '商品': {'sh518880', 'sz159980', 'sz159981', 'sz159985', 'sz161226'},
    '跨境油气': {'sh513350', 'sz162411', 'sz162719'},
    '其他跨境含混合市场': set(('sh513080 sh513090 sh513100 sh513120 sh513190 sh513310 '
                       'sh513500 sh513520 sh513910 sz159502 sz159509 sz159561 sz159636 '
                       'sz159892 sz159920 sz161128').split()),
    '其余股票代理': set(),
}
KEYS = list(BUCKETS)
CLASS = {c: k for k, codes in BUCKETS.items() for c in codes}
assert len(CLASS) == sum(map(len, BUCKETS.values()))
WHITE_CODES = dict(zip('ABCDEFGHIJ', ('sh588000 sz159915 sz159949 sz159967 sh510500 '
                                     'sh512100 sh510300 sh510050 sz159781 sz159901').split()))


def read(path):
    with (ROOT / path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def save(path, header, rows):
    with (OUT / path).open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(header.split())
        for row in rows:
            assert len(row) == len(header.split())
            writer.writerow([f'{v:.10f}' if isinstance(v, float) else v for v in row])


def quotes(code):
    return {r['date']: r for r in read('baseline/quotes/' + code + '.csv')}


def strict(path):
    return [r for r in read('audit/halts_' + path + '.csv')
            if r['情景'] == 'strict' and r['样本'] in (WHITE, ETF, INDEX)]


def bucket(weights):
    values = dict.fromkeys(KEYS, 0.)
    for c, w in weights.items():
        values[CLASS.get(c, KEYS[-1])] += w
    # Gross, broad equity proxy, proxy excluding three oil/gas products.
    v = list(values.values())
    return sum(v), sum(v[3:]), sum(v[4:]), v


index = quotes(TICKER)
calendar = sorted(index)
prev = dict(zip(calendar[1:], calendar))
dates = [d for d in calendar if START <= d <= END]
assert len(dates) == 134 and dates[0] == START and dates[-1] == END
splits = {(r['date'], r['code']): float(r['new_per_old']) for r in read('baseline/splits.csv')}
assert not any(c == TICKER and d in dates for d, c in splits)
assert not any(r['code'] == TICKER and r['ex'] in dates for r in read('baseline/cash_dividends.csv'))
assert not any(r['ticker'] == TICKER and r['date'] in dates for r in read('audit/halts.csv'))
nav = defaultdict(dict)
orders = defaultdict(list)
for r in strict('nav'):
    nav[r['样本'], r['成交价']][r['日期']] = r
for r in strict('orders'):
    orders[r['样本'], r['成交价'], r['日期']].append(r)
prices = {c: quotes(c) for c in sorted({r['标的'] for rows in orders.values() for r in rows})}
assert all(list(bydate) == dates for bydate in nav.values())

# Rebuild the public target, leaving an unavailable signal as None (no trade).
raw = {}
for r in read('baseline/white_signals.csv'):
    if prev[START] <= r['date'] <= prev[END] and r['tag'] not in ('?', ''):
        raw[WHITE, r['date']] = {WHITE_CODES[t[0]]: int(t[1:]) / 100
                                for t in r['tag'].split() if t != '-'}
for r in read('baseline/allweather_weights.csv'):
    if r['status'] == 'usable':
        w = raw.setdefault((ETF, r['date']), {})
        assert r['ticker'] not in w
        w[r['ticker']] = float(r['strict_target_weight'])
signals = {(r['样本'], r['基准执行日']): r for r in read('audit/signals.csv')}
targets = {}
for name, count in [(WHITE, 130), (ETF, 125)]:
    for day in dates:
        signal = signals[name, day]
        assert signal['信号日期或缺行日期'] == prev[day] < day
        weights = raw.get((name, prev[day]))
        assert (signal['纳入'] == '1') == (weights is not None)
        if weights is not None:
            assert all(w > 0 for w in weights.values()) and sum(weights.values()) <= 1 + 1e-9
            targets[name, day] = bucket(weights)
    assert sum((name, d) in targets for d in dates) == count


def actual(name, phase):
    """Recover strict holdings after fills. Use their closing weights only on later days."""
    held, result = defaultdict(float), {}
    for d in dates:
        for c in held:
            held[c] *= splits.get((d, c), 1.)
        for o in orders[name, phase, d]:
            c, side = o['标的'], o['方向']
            assert side in ('buy', 'sell')
            assert abs(float(o['价格']) - float(prices[c][d][phase])) < 1e-8
            held[c] += float(o['份额']) * (1 if side == 'buy' else -1)
            assert held[c] >= -1e-9
        a = nav[name, phase][d]
        total = float(a['收盘净值'])
        weights = {c: q * float(prices[c][d]['close']) / total
                   for c, q in held.items() if q > 1e-10}
        assert abs(sum(weights.values()) + (float(a['现金']) + float(a['应收红利'])) / total - 1) < 1e-8
        result[d] = bucket(weights)
    return result


def playback(phase, schedule, initial_fraction=None):
    """Buy and hold a fixed sleeve, or rebalance once per scheduled session."""
    cash = peak = 1.
    qty = fees = drawdown = turnover = 0.
    history = []
    for day in dates:
        p, close = (float(index[day][k]) for k in (phase, 'close'))
        before = cash + qty * p
        w = schedule.get(day)
        trade = 0.
        if initial_fraction is not None and day == START:
            # Spend this fixed budget inclusive of the initial commission, then hold.
            trade = initial_fraction / (1 + FEE)
        elif w is not None:
            assert -1e-8 <= w <= 1 + 1e-8
            # Same pre-fee sizing and cash cap as audit/check.py.
            trade = min(min(1., max(w, 0.)) * before - qty * p, max(0., cash) / (1 + FEE))
        fee = abs(trade) * FEE
        cash -= trade + fee
        qty += trade / p
        assert min(cash, qty) > -1e-9
        fees += fee
        turnover += abs(trade) / before
        value = cash + qty * close
        peak = max(peak, value)
        drawdown = max(drawdown, 1 - value / peak)
        history.append((w, p, trade, fee, qty, cash, value, 1 - cash / value))
    return history, (100 * (value - 1), 100 * drawdown, 100 * turnover, 100 * fees,
                     100 * mean(r[-1] for r in history))


summary, detail, composition = [], [], []
for phase in ('open', 'close'):
    full, stats = playback(phase, {}, 1.)
    assert all(abs(r[-2] - float(nav[INDEX, phase][d]['收盘净值'])) < 1e-9
               for d, r in zip(dates, full))
    index_return = stats[0]
    for name in (WHITE, ETF):
        base = nav[name, phase]
        copied = 100 * (float(base[END]['收盘净值']) - 1)
        paid = 100 * sum(float(o['费用']) for d in dates for o in orders[name, phase, d])
        dot = mean(1 - float(r['现金']) / float(r['收盘净值']) for r in base.values())
        held = actual(name, phase)
        for d in dates:
            t = targets.get((name, d))
            composition.append([name, phase, d, prev[d], signals[name, d]['纳入'],
                                *(t[:3] if t else [None] * 3), *held[d][:3], *held[d][3]])
        tests = [('Dot事后固定', {}, dot)]
        controls = ['前披露总仓', '前披露股票代理', '前披露股票代理去跨境油气']
        for i, label in enumerate(controls if name == ETF else controls[:2]):
            tests.append((label, {d: targets[name, d][i] for d in dates if (name, d) in targets}, None))
        # First session uses the pre-window disclosure, then previous close every day.
        tests.append(('前收实际股票代理', {d: targets[name, d][1] if d == START
                                     else held[prev[d]][1] for d in dates}, None))
        for label, plan, fixed in tests:
            history, stats = playback(phase, plan, fixed)
            diff = copied - stats[0]
            if fixed is not None:
                assert abs(stats[0] - dot * index_return) < 1e-8
                if phase == 'open':
                    expected = (44.07, -7.64, -13.62, -5.98) if name == WHITE else (89.55, -15.53, -15.23, .30)
                    assert tuple(round(x, 2) for x in (100 * dot, stats[0], copied, diff)) == expected
            # Additive accounting at realized position sizes, not a zero-fee rerun.
            fee_gap = stats[3] - paid
            summary.append([name, phase, label, len(plan) or 1, copied, stats[0], diff,
                            paid, fee_gap, diff - fee_gap, *stats[1:],
                            100 * (fixed if fixed is not None else mean(plan.values()))])
            for d, row in zip(dates, history):
                source = '全期' if fixed is not None else prev[d]
                detail.append([name, phase, label, d, source, fixed if d == START and fixed is not None
                               else row[0], *row[1:], float(base[d]['收盘净值'])])

save('results.csv', '样本 成交价 方法 设权日数 跟单收益% 对照收益% 跟单减对照百分点 跟单费用占本金% 费用差贡献百分点 余项百分点 对照最大回撤% 对照双边换手% 对照费用占本金% 对照日均收盘仓位% 设权日平均目标%', summary)
save('weights.csv', '样本 成交价 日期 前交易日 披露纳入 披露总仓 披露股票代理 披露股票去跨境油气 实际总仓 实际股票代理 实际股票去跨境油气 ' + ' '.join(KEYS), composition)
save('daily.csv', '样本 成交价 方法 日期 数据截止 目标权重 510300价格 成交额买正卖负 费用 收盘份额 现金 收盘净值 收盘仓位 跟单净值', detail)
print(f'通过 {len(composition)} 组持仓核对，{len(summary)} 组对照，{len(detail)} 条逐日记录。')
