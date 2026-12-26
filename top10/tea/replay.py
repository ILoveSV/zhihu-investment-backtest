"""Check four reported levels. Test the sensitivity to missing exposure and security choices."""
import csv
from pathlib import Path
from statistics import fmean

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = ROOT / 'baseline'
END = '2026-12-25'
FEE = .0005


def read(p):
    with p.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write(name, header, rows):
    with (HERE / name).open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(header.split())
        writer.writerows(rows)


def prices(code):
    return {r['date']: r for r in read(BASE / 'quotes' / (code+'.csv'))}


observations = read(HERE / 'observations.csv')
levels = {r['date']: int(r['level']) for r in observations if r['level']}
weights = {r['date']: float(r['weight']) for r in observations if r['weight']}
series = prices('sse_price_index')
days = list(series)
assert days == sorted(days) and len(levels) == 4
assert len(weights) == 10 and list(weights) == sorted(weights)
first, second = min(weights), max(weights)
assert (first, second) == ('2026-06-23', '2026-12-17')
assert all(0 < w < 1 for w in weights.values())
assert all(r['display_time'].split()[-1] > '15:00' for r in observations if r['weight'])
assert weights['2026-08-24'] == .95 and weights['2026-08-26'] == .70


def ma(i, n):
    assert i >= n-1
    return fmean(float(series[d]['close']) for d in days[i-n+1:i+1])


def check_levels():
    errors, rows = {}, []
    for n in range(200, 261):
        points = {d: ma(days.index(d), n) for d in levels}
        gaps = [abs(points[d]-levels[d]) for d in levels]
        errors[n] = fmean(gaps)
        rows.append([n, *[round(v, 5) for v in points.values()],
                     round(errors[n], 5), round(max(gaps), 5), sum(int(points[d])==levels[d] for d in levels)])
    best = min(errors, key=errors.get)
    assert best == 250 and rows[best-200][-1] == 4
    write('levels.csv', 'period '+' '.join(levels)+' mean_abs_error max_abs_error floor_matches', rows)
    print('MA250 / MA240 errors', round(errors[250], 4), round(errors[240], 4))
    # Independent of the holding experiment. No order is created from a crossover.
    cross = []
    for i,d in enumerate(days):
        if not '2026-01-01' <= d <= END:
            continue
        if ma(i-1,60) >= ma(i-1,best) and ma(i,60) < ma(i,best):
            cross.append(d)
    assert cross == ['2026-08-19']
    for r in read(ROOT/'signals'/'crossings.csv'):
        if (r['index'],r['slow']) == ('000001','250'):
            assert cross == [r['signal']]


def simulate(code, phase, label, targets):
    quotes = prices(code)
    fills = {days[days.index(d)+1]: d for d in targets}
    holding_days = [d for d in days if first < d <= END]
    assert set(fills) <= set(holding_days) <= quotes.keys()
    assert not any(r['code']==code and r[k] in holding_days
                   for table,k in [('cash_dividends.csv','ex'),('splits.csv','date')]
                   for r in read(BASE/table))
    cash = peak = 1.
    units = mdd = 0.
    ledger, daily = [], []
    for d in holding_days:
        q = quotes[d]
        if d in fills:
            assert float(q['volume'])>0 and float(q['high'])>float(q['low'])
            assert not any((r['ticker'],r['date'],r['phase']) == (code,d,phase)
                           for table in [ROOT/'audit'/'halts.csv', BASE/'additional_halts.csv'] for r in read(table))
            signal = fills[d]
            px = float(q[phase])
            before = cash + units*px
            target = targets[signal]
            order = target*before - units*px
            ledger.append([code,phase,label,signal,d,round(units*px/before,8),target,px,
                           round(order,10),round(abs(order)*FEE,12)])
            cash -= order+abs(order)*FEE
            units += order/px
        value = cash + units*float(q['close'])
        assert cash >= 0 and units > 0
        peak = max(peak, value)
        mdd = max(mdd,1-value/peak)
        daily.append([code,phase,label,d,round(cash,10),round(units,10),round(value,10)])
    return [code,phase,label,holding_days[0],END,len(daily),round((value-1)*100,6),round(mdd*100,6)],ledger,daily


def main():
    check_levels()
    results, orders, path = [], [], []
    for code in ['sh510210','sh510300','sz159915']:
        for phase in ['open','close']:
            for name,targets in [('sampled', weights),
                                 ('two_points',{first:weights[first],second:weights[second]}),
                                 ('hold',{first:weights[first]})]:
                row, trades, nav = simulate(code,phase,name,targets)
                results.append(row)
                orders.extend(trades)
                path.extend(nav)
                # Rebuild terminal wealth from signed flows at the actual model prices.
                net = sum(t[-2] / t[-3] for t in trades) * float(prices(code)[END]['close'])
                net -= sum(t[-2] + t[-1] for t in trades)
                assert abs(net*100-row[-2]) < 2e-6
                assert len(trades) == len(targets)
                assert all(o[3]<o[4] for o in trades)
                if name == 'sampled':
                    full = nav
                elif name == 'two_points':
                    assert [r[3:] for r in full if r[3]<='2026-06-29'] == [r[3:] for r in nav if r[3]<='2026-06-29']
                    prior = nav
                else:
                    assert [r[3:] for r in prior if r[3]<=second] == [r[3:] for r in nav if r[3]<=second]
    write('results.csv','ticker fill model start end sessions return_pct mdd_pct',results)
    write('orders.csv','ticker fill model observation trade weight_before target price signed_amount cost',orders)
    write('daily.csv','ticker fill model date cash shares nav',path)
    print('Checked',len(results),'sampled, two-point and hold scenarios,',len(orders),'orders')


if __name__ == '__main__':
    main()
