"""Reconcile published balances and reader simulations. No same-day signal fills."""
from pathlib import Path
import csv
from decimal import Decimal
import io
import re
from math import prod
import sys
from collections import Counter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DOT, BASE = ROOT/'dot记录', ROOT/'baseline'
END, KEY, NEXT = '2026-12-25', '2026-11-27', '2026-11-30'


def rows(p):
    with p.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def save(name, headers, data):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator='\n')
    w.writerow(headers.split())
    for row in data:
        assert len(row) == len(headers.split())
        w.writerow([f'{v:.8f}' if isinstance(v, float) else v for v in row])
    if '--check' in sys.argv:
        assert (HERE/name).read_bytes() == buf.getvalue().encode(), name
    else:
        (HERE/name).write_bytes(buf.getvalue().encode())


def draw(x):
    hi = i = j = 0
    worst = 0
    for k, v in enumerate(x):
        if v > x[hi]:
            hi = k
        dd = 100*(1-v/x[hi])
        if dd > worst:
            i, j, worst = hi, k, dd
    return worst, i, j


def ret(start, end):
    return 100*(end/start-1)


book = rows(HERE/'ledger.csv')
dates = [r['date'] for r in book]
assert len(set(dates)) == len(book) == 1618 and dates == sorted(dates)
assert dates[0] == '2020-04-26' and dates[-1] == END
assert Counter(r['log_hint'] for r in book) == dict(lots=738, time=636, other=180, empty=64)
nav = {r['date']:Decimal(r['nav']) for r in book}
archive = (DOT/'白云飞_2020年初始账本目录.md').read_text()
pairs = re.findall(r'\| *(\d{4}-\d\d-\d\d) *\| *([.0-9]+) *\|', archive)
assert all(nav.get(d) == Decimal(v) for d, v in pairs if d <= END)
assert set(d for d, v in pairs if d <= END) == set(dates)
bal = {r['date']:Decimal(r['assets_yuan']) for r in book}
assert bal[dates[0]] == 1000000
assert max(abs(bal[d]-nav[d]*1000000) for d in dates) <= 50
for prev, row in zip(dates, book[1:]):
    assert bal[row['date']] - bal[prev] == Decimal(row['pnl_yuan']), row['date']
    assert abs(ret(bal[prev], bal[row['date']])-Decimal(row['change_pct'])) <= Decimal('.005')
assets = {d:float(a) for d, a in bal.items()}
rank = sorted(((assets[t]/assets[s],t) for s,t in zip(dates,dates[1:])),reverse=True)
gross = assets[END]/assets[dates[0]]
assert abs(prod(x for x,d in rank)-gross)<1e-10
assert rank[1][1] == KEY
stress = []
for k in (0,1,3,5,10):
    samples = [('none',[])] if k == 0 else [('best',rank[:k]),('worst',rank[-k:][::-1])]
    for label, days in samples:
        kept = gross/prod(x for x,d in days)
        stress.append([label,k,ret(1,kept),100*(gross-kept),' '.join(d for x,d in days)])
save('concentration.csv','set n return_pct_if_flat original_minus_flat_pp dates',stress)
screens = (DOT/'宜昌白云飞_早期财富号逐笔补录.md').read_text()
values = re.findall(r'^\| (202[0-6])[^|]*\| ([+−\d.]+)% \| ([+−\d.]+)% \|', screens, re.M)
screen = {yr:[float(k.replace('−','-')) for k in (s,t)] for yr,s,t in values}
assert len(screen) == 7
assert bal['2026-07-22'] == Decimal('2554861.61')
annual = []
for yr in sorted(screen):
    before = max([d for d in dates if d[:4] < yr] or [dates[0]])
    ends = [max(d for d in dates if d.startswith(yr))]
    if yr == '2026':
        ends = ['2026-07-22', '2026-08-04', END]
    else:
        assert screen[yr][0] == screen[yr][1]
    for k, last in enumerate(ends):
        ds = [d for d in dates if before <= d <= last]
        change = ret(assets[before], assets[last])
        screenshot = screen[yr][k] if k < 2 else ''
        if screenshot != '':
            assert round(change, 2) == screenshot
        dd, peak, low = draw([assets[d] for d in ds])
        full = [d for d in dates if d <= last]
        life, top, trough = draw([assets[d] for d in full])
        if yr == '2026':
            assert (round(life,2),full[trough]) == (19.25,'2026-04-07')
        if yr == '2022':
            assert (round(life,2),full[trough]) == (17.37,'2022-04-26')
        annual.append([before,last,len(ds)-1,bal[before],bal[last],change,
                       float(ret(nav[before],nav[last])),screenshot,dd,ds[peak],ds[low],
                       life,full[top],full[trough]])
save('annual.csv','base end days assets_base assets_end assets_ret_pct nav_ret_pct screenshot_pct '
     'period_mdd_pct peak trough lifetime_mdd_pct all_peak all_trough', annual)

# For both windows the initial reader account is cash 1. The author's baseline is
# the preceding close. Also report a separate close-to-close sensitivity.
ref = {(r['start'],r['fill']):r for r in rows(HERE.parent/'white/scenarios.csv') if r['scenario']=='all'}
tags = {r['date']:r['tag'] for r in rows(BASE/'white_signals.csv')}
assert [tags[d] for d in ['2026-11-25','2026-11-26',KEY,NEXT]] == ['-','-','D50 I50','D50 A50']
strict = {(r['日期'],r['成交价']):float(r['收盘净值']) for r in rows(ROOT/'audit/halts_nav.csv')
          if r['样本']=='宜昌白云飞' and r['情景']=='strict'}
comparison, monthly, daily = [], [], []
for start, n in [('2025-12-26',242), ('2026-06-12',134)]:
    ds = dates[dates.index(start)-1:]
    assert len(ds) == n + 1
    a = [assets[d]/assets[ds[0]] for d in ds]
    dd, pk, lo = draw(a)
    for fill in ('open','close'):
        baseline = rows(BASE/f'white_{start}_{fill}_nav.csv')
        assert [r['date'] for r in baseline] == ds[1:]
        b = [1.] + [float(r['nav']) for r in baseline]
        bench = rows(BASE/f'CSI300_ETF_{start}_{fill}_nav.csv')
        assert [r['date'] for r in bench] == ds[1:]
        if n == 134:
            assert all(abs(strict[d,fill]-w)<1e-10 for d,w in zip(ds[1:],b[1:]))
        r = ref[start,fill]
        result = ret(1, b[-1])
        before_fee = float(r['zero_fee_return_pct'])
        dd2, _, _ = draw(b)
        assert abs(result-float(r['return_pct'])) < 1e-7 and abs(dd2-float(r['mdd_pct'])) < 1e-7
        # These are additive changes relative to initial wealth, not daily returns.
        changes = [100*((a[i]-a[i-1])-(b[i]-b[i-1])) for i in range(1,len(ds))]
        gap = 100*(a[-1]-b[-1])
        assert abs(sum(changes) - gap) < 1e-9
        k = ds.index(KEY)
        assert ds[k+1] == NEXT and b[k] == b[k-1]
        assert ds[1+changes.index(max(changes))] == KEY
        comparison.append([start,fill,n,ds[0],ret(1,a[-1]),dd,ds[pk],ds[lo],result,dd2,
                           before_fee,before_fee-result,ret(1,float(bench[-1]['nav'])),gap,
                           changes[k-1],sum(changes[k-1:k+1]),gap-changes[k-1],
                           ret(a[1],a[-1]),ret(b[1],b[-1])])
        for month in sorted(set(d[:7] for d in ds[1:])):
            idx = [i for i, d in enumerate(ds) if i and d[:7] == month]
            L,R = idx[0]-1,idx[-1]
            monthly.append([start,fill,ds[L],ds[R],R-L,ret(a[L],a[R]),ret(b[L],b[R]),sum(changes[L:R])])
        if fill == 'open':
            for i, day in enumerate(ds[1:],1):
                daily.append([start,day,ds[i-1],tags.get(ds[i-1],'missing'),tags.get(day,'missing'),
                              ret(a[i-1],a[i]),ret(b[i-1],b[i]),changes[i-1]])
save('comparison.csv','first fill days author_base author_pct author_mdd_pct author_peak author_trough '
     'reader_pct reader_mdd_pct reader_zero_fee_pct fee_drag_pp etf510300_pct gap_pp nov27_pp '
     'nov27_and_30_pp other_than_nov27_pp author_from_first_close_pct reader_from_first_close_pct', comparison)
save('monthly.csv','first fill base last days author_pct reader_pct contribution_to_gap_pp',monthly)
save('daily.csv','first date prior prior_target reported_end_target author_pct reader_open_pct contribution_to_gap_pp',daily)

quotes = []
for code in ('sz159967','sz159781'):
    q = {r['date']:r for r in rows(BASE/f'quotes/{code}.csv')}
    for day in (KEY, NEXT):
        v = [float(q[day][field]) for field in ['open','high','low','close']]
        quotes.append([day,code,*v,ret(v[0],v[-1])])
win = next(x for x in daily if x[0]=='2026-06-12' and x[1]==NEXT)
assert abs(win[-2]-ret(1.0005,sum(row[-2]/row[2] for row in quotes if row[0]==NEXT)/2)) < 1e-7
save('event.csv','date ticker open high low close open_to_close_pct',quotes)
print('OK: 1,618 dates, 1,617 signed P&Ls, 2 screenshot dates, 4 reader paths, 376 daily open comparisons.')
