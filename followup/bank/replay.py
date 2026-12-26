"""Compare the 10%/20% budgets, calendar and MA120 instruments without same-day signals."""
import csv
from datetime import date
from bisect import bisect_left
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
OLD = HERE.parents[1] / 'top10' / 'bank'
FEE, CAP = .0005, .20


def read(path):
    with path.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def write(name, header, rows):
    with (HERE/name).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(header.split())
        for row in rows:
            w.writerow(round(v, 8) if isinstance(v, float) else v for v in row)


quotes = {r['date']: (float(r['open']), float(r['close'])) for r in read(OLD/'prices.csv')}
index = {r['date']: float(r['close']) for r in read(HERE/'index.csv')}
days = list(quotes)
assert days == sorted(index) and len(days) == 298 and days[120] == '2026-04-08'
assert days[-1] == '2026-12-25'
signal = {}
for i in range(120, len(days)):
    # Both input series have at most 3 decimals. Compare in integer mills.
    for name, series in [('512800', {d: q[1] for d, q in quotes.items()}), ('399986', index)]:
        past = [round(series[d]*1000) for d in days[i-120:i]]
        signal[name, days[i]] = (past[-1]/1000, sum(past)/120000, int(past[-1]*120 < sum(past)))


def schedule(start, mode):
    first = date.fromisoformat(start)
    if mode == 'weekly':
        periods = {}
        for d in days[days.index(start):]:
            periods.setdefault(date.fromisoformat(d).isocalendar()[:2], d)
        return list(periods.values())
    # First partial month included. Then the specified date, rolled to the right.
    anchors = [first.replace(month=m, day=mode).isoformat() for m in range(first.month+1, 13)]
    return [start] + [days[bisect_left(days, a)] for a in anchors]


def replay(start, mode, basis, budget, phase, plan, orders=None):
    dates = schedule(start, mode)
    selected = [d for d in dates if signal[basis, d][-1]]
    cash = peak = 1.
    units = mdd = max_w = 0.
    count = over = 0
    key = [start, mode, basis, budget, phase, plan]
    per = budget/len(dates)
    if plan == 'matched':
        per *= len(selected)/len(dates)
    for i in range(days.index(start), len(days)):
        d = days[i]
        op, cl = quotes[d]
        if d in dates:
            p = op if phase == 'open' else cl
            market = p*units
            nav = cash+market
            order = 0.
            if d in selected or plan != 'filtered':
                # (market + order)/(nav - fee*order) <= 20%
                order = max(0., min(per/(1+FEE), (CAP*nav-market)/(1+CAP*FEE)))
            cash -= order*(1+FEE)
            units += order/p
            count += int(order > 0)
            assert order == 0 or units*p/(cash+units*p) <= CAP+1e-12
            if orders is not None:
                orders.append(key + [days[i-1], d, *signal[basis,d], p, order*100, cash*100])
        value = cash+units*cl
        peak = max(peak, value)
        mdd = max(mdd, 1-value/peak)
        max_w = max(max_w, units*cl/value)
        over += int(units*cl/value > CAP+1e-12)
    if plan in ('filtered', 'matched'):
        assert abs(1-cash-per*(len(selected) if plan=='filtered' else len(dates))) < 1e-10
    return key + [len(dates), len(selected), count, (1-cash)*100/(1+FEE), (1-cash)*100,
                  (value-1)*100, mdd*100, max_w*100, over]


def main():
    outputs, orders, tests = [], [], []
    old = read(OLD/'results.csv')
    refs = {('monthly','filtered'): .71, ('monthly','all'): 2.06, ('monthly','matched'): .30,
            ('weekly','filtered'): .59, ('weekly','all'): 1.94, ('weekly','matched'): .27}
    matched = 0
    for start in ['2026-04-08', '2026-06-12']:
        anchor = int(start[-2:])
        for phase in ('open','close'):
            for basis in ('512800', '399986'):
                for mode in (anchor, 1, 'weekly'):
                    for budget in (.1, .2):
                        for plan, label in [('filtered','低于均线'), ('all','每期都投'), ('matched','同支出均摊_事后')]:
                            row = replay(start, mode, basis, budget, phase, plan, orders)
                            outputs.append(row)
                            if basis == '512800' and mode == anchor and budget == .1:
                                ref, = [r for r in old if (r['起始日'], r['成交价'], r['节奏'], r['方案']) == (start,phase,'每月',label)]
                                assert abs(row[11]-float(ref['总账户回报_pct'])) < 1e-6
                                matched += 1
                            if (start, phase, basis, budget) == ('2026-06-12','open','512800',.2) and mode != anchor:
                                assert round(row[11], 2) == refs['monthly' if mode==1 else 'weekly', plan]
                                if mode == 1 and plan == 'all':
                                    assert round(row[9], 2) == 18.65
                                matched += 1
                for num in range(1, 26):
                    f, a, m = [replay(start, num, basis, .2, phase, p) for p in ('filtered','all','matched')]
                    tests.append([start, phase, basis, num, f[7], f[10], f[11], a[11], m[11], f[11]-a[11], f[11]-m[11]])
    assert matched == 18 and len(outputs) == 144 and len(tests) == 200
    key = 'start day_or_weekly signal budget fill plan '
    write('results.csv', key+'periods triggers trades notional_pct outlay_pct return_pct mdd_pct max_close_weight_pct closes_over_20', outputs)
    write('orders.csv', key+'prior date close ma120 below execution_px notional_pct cash_after_pct', orders)
    write('dates.csv', 'start fill signal day triggers outlay_pct filtered_pct all_pct matched_pct vs_all_pp vs_matched_pp', tests)
    write('comparison.csv', 'prior date etf_close etf_ma120 etf_below idx_close idx_ma120 idx_below',
          [[days[i-1], d, *signal['512800', d], *signal['399986', d]] for i,d in enumerate(days) if i >= 120])
    for start in ('2026-04-08','2026-06-12'):
        for b in ('512800', '399986'):
            group = [r for r in tests if r[:3] == [start, 'open', b]]
            print(start,b,'better than all/matched, median',sum(r[-2]>1e-9 for r in group),
                  sum(r[-1]>1e-9 for r in group), round(median(r[-1] for r in group),4))


if __name__ == '__main__':
    main()
