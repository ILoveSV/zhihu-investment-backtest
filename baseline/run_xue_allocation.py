"""Illustration based on Xue Hongyan's 2026-11-12 article, not his account."""
import csv
from itertools import product
from replay_model import cal, run
starts={'2026-11-13':'post-publication, <6mo','2026-06-12':'retro half-year','2025-12-26':'retro annual'}
with open('xue_allocation_proxy.csv','w',newline='',encoding='utf8') as f:
    writer=csv.writer(f);writer.writerow(['start','end','fill','scope','portfolio','return_pct','mdd_pct'])
    for start,fill in product(starts,('open','close')):
        y=cal[cal.index(start)-1]
        for label,w in [('30equity70shortbond',{'sh510300':.3,'sh511360':.7}),('100equity',{'sh510300':1.})]:
            r=run({y:w},start,fee=.0005,period=fill)
            assert not r['blocked'] and r['trades']==1
            writer.writerow([start,r['end'],fill,starts[start],label,r['return_pct'],r['mdd_pct']])
