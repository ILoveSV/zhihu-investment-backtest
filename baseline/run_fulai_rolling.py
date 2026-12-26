"""Fixed entry-date sensitivity for the 20/40 ETF-price proxy, not independent samples."""
import calendar,csv
from datetime import date
from bisect import bisect_left
from replay_model import cal,run,prices
assets=('sh510300','sz159915')
target={}
prev=None
for i in range(39,len(cal)-1):
    d=cal[i]
    m={c:prices(c,d,'close')/prices(c,cal[i-20],'close')-1 for c in assets}
    c=max(assets,key=m.get)
    c=c if prices(c,d,'close')>sum(prices(c,x,'close') for x in cal[i-39:i+1])/40 else ''
    target[d]=c
with open('fulai_rolling.csv','w',encoding='utf8',newline='') as f:
    w=csv.writer(f);w.writerow(['start','end','execution','ma_filter_return_pct','equal_hold_return_pct','excess_points'])
    for month in range(2,7):
        start=cal[bisect_left(cal,date(2026,month,1).isoformat())]
        d=date.fromisoformat(start)
        end=cal[bisect_left(cal,date(d.year,month+6,min(d.day,calendar.monthrange(d.year,month+6)[1])).isoformat())]
        first=cal.index(start)-1
        s={}; last=None
        for day in cal[first:cal.index(end)]:
            c=target[day]
            if c!=last:s[day]={c:1.} if c else {}
            last=c
        for execution in ('open','close'):
            a=run(s,start,end,period=execution)['return_pct']
            b=run({cal[first]:dict.fromkeys(assets,.5)},start,end,period=execution)['return_pct']
            w.writerow([start,end,execution,*[round(v,6) for v in (a,b,a-b)]])
