"""Compare signal sources while keeping the executable funds and costs fixed."""
import csv
import os
import sys
from bisect import bisect_right
from pathlib import Path
from math import isclose, fsum
from decimal import Decimal

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / 'baseline'
sys.path.insert(0, str(BASE))
from collect import quotes, validate

# The original engine resolves inputs relative to its current working directory.
cwd = Path.cwd()
try:
    os.chdir(BASE)
    from replay_model import cal, run
finally:
    os.chdir(cwd)

ASSETS = ('sh510300', 'sz159915')
YEAR, COMMON, END = '2025-12-26', '2026-06-12', '2026-12-25'


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write(name, rows):
    with (HERE/name).open('w',encoding='utf-8-sig',newline='') as f:
        w = csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def get_signals(days, prices, start, end):
    for i in range(days.index(start)-1, days.index(end)):
        assert i >= 39
        day = days[i]
        momentum, above = {}, {}
        for code in ASSETS:
            prev = prices[code]
            momentum[code] = prev[day]/prev[days[i-20]]-1
            above[code] = prev[day] > fsum(prev[t] for t in days[i-39:i+1])/40
        leader = max(ASSETS, key=momentum.get)
        chosen = leader if above[leader] else ''
        eligible = max((c for c in ASSETS if above[c]), key=momentum.get, default='')
        yield dict(signal=day, trade=days[i+1], roc300=round(100*momentum[ASSETS[0]],8),
                   roc399006=round(100*momentum[ASSETS[1]],8),
                   above300=int(above[ASSETS[0]]), above399006=int(above[ASSETS[1]]),
                   above_ma=chosen,top_eligible_ma=eligible)


def targets(rows, mode):
    last = None
    result = {}
    for r in rows:
        asset = r[mode]
        if last != asset:
            result[r['signal']] = {asset:1.} if asset else {}
        last = asset
    return result


def rotation(days, inputs):
    windows = [(YEAR,END),(COMMON,END)]
    old = read(BASE/'fulai_rolling.csv')
    windows += [(r['start'],r['end']) for r in old if r['execution']=='open']
    allrows, paths = [], []
    baseline = read(BASE/'fulai_style_results.csv')
    for start,end in windows:
        by_feed = {key:list(get_signals(days, series, start,end)) for key,series in inputs.items()}
        trade_days = cal[cal.index(start):cal.index(end)+1]
        for key, seq in by_feed.items():
            assert [r['trade'] for r in seq] == trade_days
            assert all(r['signal'] == cal[cal.index(r['trade'])-1] for r in seq)
            if (start,end)==(YEAR,END):
                paths += [dict(feed=key,**r) for r in seq]
        if start == COMMON:
            compare = read(BASE/'fulai_style_signals.csv')
            assert len(compare) == len(trade_days)
            for x,y in zip(compare,by_feed['ETF']):
                assert x['trade_date']==y['trade']
                assert all(x[m] == y[m] for m in ('above_ma','top_eligible_ma'))
        for fill in ('open','close'):
            passive = run({by_feed['index'][0]['signal']:dict.fromkeys(ASSETS,.5)},
                          start,end,period=fill)['return_pct']
            for mode in ('above_ma','top_eligible_ma'):
                diffs = sum(a[mode] != b[mode] for a,b in zip(by_feed['index'],by_feed['ETF']))
                for feed,seq in by_feed.items():
                    res = run(targets(seq,mode),start,end,period=fill)
                    assert not res['blocked']
                    ret = res['return_pct']
                    if feed=='ETF' and start==COMMON:
                        oldrow = next(x for x in baseline if x['strategy']==mode and x['fill']==fill)
                        assert isclose(ret,float(oldrow['return_pct']),abs_tol=1e-8)
                    if feed=='ETF' and mode=='above_ma' and (start,end) not in windows[:2]:
                        oldrow = next(x for x in old if x['start']==start and x['execution']==fill)
                        assert abs(ret-float(oldrow['ma_filter_return_pct']))<.000001
                    allrows.append(dict(start=start,end=end,fill=fill,mode=mode,feed=feed,
                                    days=len(seq),different_days=diffs,cash_targets=sum(not r[mode] for r in seq),
                                    return_pct=round(ret,6),mdd_pct=round(res['mdd_pct'],6),
                                    trade_days=res['trades'],hold_pct=round(passive,6),
                                    vs_hold_pp=round(ret-passive,6)))
    write('rotation.csv',allrows)
    write('paths.csv',paths)
    assert len(allrows)==56 and len(paths)==2*len(cal[cal.index(YEAR):cal.index(END)+1])
    print('PASS 56 simulations; matched 134 reference targets × 2 and 14 ETF returns')


def crosses(days, prices):
    rows = []
    for symbol,series in prices.items():
        for n in [240,250]:
            for i,d in enumerate(days):
                if d < '2026-01-01':
                    continue
                def mean(j,k):
                    assert j>=k-1
                    return sum(Decimal(str(series[t])) for t in days[j-k+1:j+1])/k
                a,b = mean(i,60),mean(i,n)
                x,y = mean(i-1,60),mean(i-1,n)
                if not (x>=y and a<b):
                    continue
                nxt = bisect_right(cal,d)
                rows.append(dict(index=symbol,slow=n,prior=days[i-1],prior_gap=round(x-y,5),
                                 signal=d,ma60=round(a,5),ma_long=round(b,5),gap=round(a-b,5),
                                 next_session=cal[nxt] if nxt < len(cal) else ''))
    write('crossings.csv',rows)
    print('MA crossings',len(rows))


def main():
    rows = read(HERE/'closes.csv')
    validate(rows)
    days = [r['date'] for r in rows]
    assert days[-len(cal):] == cal
    def series(key):
        return {r['date']:float(r[key]) for r in rows if r[key]}
    sse,csi = [{d:float(v) for d,v in quotes(n+'_price_index').items()} for n in ['sse','csi300']]
    chinext = series('sina')
    crosses(days,{'000001':sse,'000300':csi,'399006':chinext})
    rotation(days,{'index':dict(zip(ASSETS,(csi,chinext))),
                   'ETF':{key:series(key) for key in ASSETS}})


if __name__ == '__main__':
    main()
