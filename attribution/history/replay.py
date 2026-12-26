"""Independent price-index proxy. Signals use prior closes, entry uses the following open."""
import csv
import math
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
COST = .0005


def prices():
    with (HERE/'prices.csv').open(encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    dates = [r['date'] for r in rows]
    assert dates == sorted(set(dates)) and len(dates) == 2464
    assert dates[40] == '2017-01-03' and dates[-1] == '2026-12-25'
    def series(field):
        values = [tuple(float(r[field + name]) for name in ('300','399006')) for r in rows]
        assert all(min(v) > 0 for v in values)
        return values
    return dates, series('open'), series('close')


def signal(closes, i):
    """For trade i, never inspect close i. Break ties in favor of the CSI 300."""
    assert i >= 40
    k = max((0, 1), key=lambda a: closes[i-1][a]/closes[i-21][a])
    latest = closes[i-1][k]
    mean40 = math.fsum(bar[k] for bar in closes[i-40:i])/40
    return (k if latest > closes[i-21][k] else None,
            k if latest > mean40 else None)


def model(opens, closes, span, targets, mode):
    # A single asset or cash, no rebalancing until the desired asset changes.
    value = audit = 1.
    cash_days = trades = 0
    held, units = None, 0.
    for i in span:
        choice = targets[i][mode]
        if choice != held:
            trades += 1
            if held is not None:
                value = units * opens[i][held] * (1-COST)
                audit *= (1-COST)
            if choice is not None:
                units = value / (1+COST) / opens[i][choice]
                audit /= 1+COST
            held = choice
        if held is None:
            cash_days += 1
        else:
            # Independent product of returns from today's open to next open,
            # except on the final day, when we simply mark at the close.
            end_price = closes[i][held] if i == span[-1] else opens[i+1][held]
            audit *= end_price / opens[i][held]
    end = value if held is None else units * closes[span[-1]][held]
    assert abs(end - audit) < 1e-10
    return (end-1)*100, cash_days, trades


def main():
    dates, opens, closes = prices()
    targets = {i: signal(closes, i) for i in range(40, len(dates))}
    windows = [('year', str(y)+'-01-01', str(y)+'-12-31') for y in range(2017, 2026)]
    windows += [('jun_dec', str(y)+'-06-12', str(y)+'-12-25') for y in range(2017, 2027)]
    windows += [('rolling', '2025-12-26', '2026-12-25')]
    rows = []
    for label, first, last in windows:
        span = [i for i,d in enumerate(dates) if first <= d <= last]
        a,b = span[0], span[-1]
        hold = [(closes[b][k] / opens[a][k] / (1+COST) - 1)*100 for k in (0,1)]
        half = sum(hold)/2
        pos, pc, pt = model(opens, closes, span, targets, 0)
        ma, mc, mt = model(opens, closes, span, targets, 1)
        rows.append([label, dates[a], dates[b], len(span), *hold, half, pos, ma, pos-half, ma-half,
                     ma-pos, pc, mc, pt, mt])
    assert len(rows[-2:]) == 2 and [r[3] for r in rows[-2:]] == [134,242]
    assert [r[12:14] for r in rows[-2:]] == [[94,122],[124,144]]
    with (HERE/'results.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow('window start end days csi300_pct chinext_pct half_hold_pct positive_pct ma40_pct positive_minus_hold_pp ma40_minus_hold_pp ma40_minus_positive_pp positive_cash_days ma40_cash_days positive_trade_days ma40_trade_days'.split())
        for row in rows:
            w.writerow([round(x,8) if isinstance(x,float) else x for x in row])
    for group in ('year','jun_dec'):
        sample = [r for r in rows if r[0] == group and r[2]<'2026']
        assert len(sample) == 9
        for col in (6,7,8,9,10,11):
            s = [r[col] for r in sample]
            print(group,col,'positive', sum(x>0 for x in s), 'median',round(median(s),3))


if __name__ == '__main__':
    main()
