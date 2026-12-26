"""Replay F日知录's published 25/25/50 calendar rule, with explicitly chosen ETFs."""
import calendar,csv
from datetime import date
from itertools import product
from bisect import bisect_left
from replay_model import D,cal,run,P
for ex,v,pay in [('2025-12-26',.6542,'2025-12-31'),('2026-03-25',.5715,'2026-03-30'),('2026-06-25',.8144,'2026-06-30'),('2026-09-18',.6204,'2026-09-23'),('2026-12-22',1.1084,'2026-12-25')]:
    assert not any(c=='sh511010' for c,_,_ in D[ex])
    D[ex].append(('sh511010',v,pay))
def target_dates(start,end,months):
    i=bisect_left(cal,start); days=[cal[i]]
    if months:
        d=date.fromisoformat(start)
        for n in range(months,13,months):
            y,m=divmod(d.month-1+n,12); y+=d.year; m+=1
            j=bisect_left(cal,date(y,m,min(d.day,calendar.monthrange(y,m)[1])).isoformat())
            if j<len(cal) and cal[j]<=end: days.append(cal[j])
    return days
with open('f_rebalance_results.csv','w',newline='',encoding='utf-8') as f:
    w=csv.DictWriter(f,fieldnames=['start','end','fill','rebalance_months','trade_dates','return_pct','mdd_pct','trades','turnover_pct','blocked'],extrasaction='ignore')
    w.writeheader()
    for start,fill,months in product(('2025-12-26','2026-06-12'),('open','close'),(3,6,0)):
        end='2026-12-25'; weights={'sh510300':.25,'sz159922':.25,'sh511010':.50}
        days=target_dates(start,end,months)
        assert all(all(d in P[c] for c in weights) for d in days)
        r=run({cal[cal.index(d)-1]:weights for d in days},start,end,fee=.0005,period=fill)
        w.writerow(dict(fill=fill,rebalance_months=months,trade_dates=';'.join(days),**r))
