"""ETF-price-proxy implementation of the published 20/40 style-rotation example."""
import csv
from replay_model import cal,run,prices
start,end='2026-06-12','2026-12-25'
assets=('sh510300','sz159915')
first,last=cal.index(start)-1,cal.index(end)
variants=('ungated','positive','above_ma','top_eligible_ma','hold_equal')
signals={v:{} for v in variants}
previous={}
with open('fulai_style_signals.csv','w',newline='',encoding='utf8') as f:
    w=csv.writer(f);w.writerow(['signal_date','trade_date','300_roc20','chinext_roc20','300_above_ma40','chinext_above_ma40',*variants[:-1]])
    for i in range(first,last):
        d=cal[i]
        m={c:prices(c,d,'close')/prices(c,cal[i-20],'close')-1 for c in assets}
        above={c:prices(c,d,'close')>sum(prices(c,x,'close') for x in cal[i-39:i+1])/40 for c in assets}
        selected=max(assets,key=m.get)
        target={'ungated':selected,'positive':selected if m[selected]>0 else '',
                'above_ma':selected if above[selected] else '',
                'top_eligible_ma':max((c for c in assets if above[c]),key=m.get,default='')}
        for mode,c in target.items():
            if mode not in previous or previous[mode]!=c:
                signals[mode][d]={c:1.} if c else {}
        previous=target
        w.writerow([d,cal[i+1],*(m[c] for c in assets),*(above[c] for c in assets),*target.values()])
signals['hold_equal'][cal[first]]=dict.fromkeys(assets,.5)
with open('fulai_style_results.csv','w',newline='',encoding='utf8') as f:
    w=csv.DictWriter(f,fieldnames=['strategy','start','end','fill','return_pct','mdd_pct','trades','turnover_pct','blocked'],extrasaction='ignore');w.writeheader()
    for v,t in signals.items():
        for fill in ('open','close'):
            r=run(t,start,end,fee=.0005,period=fill)
            w.writerow(dict(strategy=v,fill=fill,**r))
