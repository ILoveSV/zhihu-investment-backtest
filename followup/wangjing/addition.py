"""Test the later 50,000-yuan purchase separately. No pre-disclosure transaction."""
import csv
from decimal import Decimal as D
from pathlib import Path

HERE=Path(__file__).resolve().parent
with (HERE/'prices.csv').open() as f:
    q={r['day']:r for r in csv.DictReader(f)}
with (HERE/'dividends.csv').open() as f:
    div=list(csv.DictReader(f))
assert max(q)=='2026-12-25'
post='2026-10-06'
entry=min(d for d in q if d>post)
assert entry=='2026-10-08'
for day,units,value in [('2026-08-28',340900,'341922.70'),('2026-09-24',340900,'341581.80'),
                        ('2026-09-30',392400,'383374.80'),('2026-10-09',392400,'376311.60'),
                        ('2026-10-16',392400,'382590.00')]:
    assert D(q[day]['sz159227_close'])*units==D(value)
out=[]
for d in (entry,'2026-10-09'):
    days=[t for t in q if t>=d]
    for code in ('sz159227','sh513820'):
        for phase in ('open','close'):
            for fee in [D('0.0005'),D(0),D('0.001')]:
                funds=D(50000)
                px=D(q[d][code+'_'+phase])
                n=int(funds/(1+fee)/px/100)*100
                cash=funds-n*px*(1+fee)
                peak,dd=funds,D(0)
                for t in days:
                    per=sum(D(x['per_share']) for x in div if x['code']==code and d<x['ex']<=t)
                    nav=cash+n*(D(q[t][code+'_close'])+per)
                    peak=max(nav,peak)
                    dd=max(dd,1-nav/peak)
                out.append([d,len(days),code,phase,fee,px,n,round(cash,2),per,
                            round(nav-funds,2),round(100*(nav/funds-1),5),round(dd*100,5)])
with (HERE/'addition.csv').open('w',newline='') as f:
    w=csv.writer(f,lineterminator='\n')
    w.writerow('entry sessions ticker phase fee price units cash div_per_unit pnl return_pct mdd_pct'.split())
    w.writerows(out)
print('PASS 5 holding snapshots and',len(out),'fresh-cash cases')
