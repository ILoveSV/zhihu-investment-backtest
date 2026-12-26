import csv
from itertools import product
X=list(csv.DictReader(open('laoguan_japan_market.csv')))
T=['8001.T','8002.T','8031.T','8053.T','8058.T']
SOURCE='https://zhuanlan.zhihu.com/p/1902499349755335305'
F=.002
# CFETS daily reference, per one JPY; reference conversion, not retail execution.
FX={'2025-12-26':.044998,'2026-06-12':.042419,'2026-12-25':.041342}
def calc(start,phase,tax):
    rows=[x for x in X if x['date']>=start and all(x[t+'_close'] for t in T)]
    s=rows[0]
    fx=FX[s['date']]
    q={t:(.2/(1+F))/fx/float(s[t+'_'+phase]) for t in T}
    jpy=0.; peak=1.; mdd=0.
    for x in rows:
        if x!=s:
            jpy+=sum(q[t]*float(x[t+'_dividend_cash_per_split_adjusted_share'] or 0)*(1-tax) for t in T)
        final=sum(q[t]*float(x[t+'_close']) for t in T)+jpy
        cny=final*(FX.get(x['date']) or float(x['jpycny_close']))
        peak=max(peak,cny);mdd=max(mdd,1-cny/peak)
    return dict(start=s['date'],end=rows[-1]['date'],phase=phase,withholding_tax=tax,cny_return_pct=100*(cny-1),jpy_return_pct=100*(final*fx-1),mdd_cny_pct=100*mdd,start_fx=fx,end_fx=FX[rows[-1]['date']],source=SOURCE)
result=[calc(s,p,t) for s,p,t in product(['2025-12-26','2026-06-12'],['open','close'],[0,.15315])]
with open('laoguan_thesis_results.csv','w') as f:
 w=csv.DictWriter(f,list(result[0]));w.writeheader();w.writerows(result)
for r in result:print(r)
