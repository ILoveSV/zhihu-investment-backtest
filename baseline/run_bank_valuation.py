from replay_model import *
from itertools import product
from collections import defaultdict
import bisect
series={'sh510050':'method_pe_sse50.csv','sh510880':'method_pe_sse_dividend.csv'}
data={code:{r['日期']:r for r in read_csv(f)} for code,f in series.items()}
end='2026-12-25'
fee=.0005

def sim(start,period,pool,valuation=None):
 calendar=[d for d in cal if start<=d<=end]
 month_open=[d for d in calendar if d[8:] and d!=start and cal[cal.index(d)-1][:7]!=d[:7]]
 assert len(month_open) in (6,12),month_open
 alloc=1/len(pool)/len(month_open)
 cash=1.
 qty=defaultdict(float)
 to_pay=defaultdict(float)
 peak=1.
 mdd=0.
 bought=0.
 actions=[]
 ledger=[]
 for d in calendar:
  for c,amount,pay in D[d]:
   if c in pool:to_pay[pay]+=amount*qty[c]
  cash+=to_pay.pop(d,0)
  if d in month_open:
   for c in pool:
    y=sorted(k for k in data[c] if k<d)[-1]
    pe=float(data[c][y][valuation or '静态市盈率'])
    price=prices(c,d,period)
    side='skip'; gross=0.
    if price:
     if not valuation or pe<10:
      gross=min(alloc,cash)/(1+fee); qty[c]+=gross/price;cash-=gross*(1+fee);bought+=gross
      side='buy'
     elif pe>100/6.4 and qty[c]:
      units=qty[c]/10; gross=units*price
      cash+=gross*(1-fee);qty[c]-=units
      side='sell'
    actions.append(dict(date=d,observation=y,ticker=c,PE=pe,side=side,gross=gross))
  nav=cash+sum(to_pay.values())+sum(qty[c]*prices(c,d,'close') for c in pool)
  peak=max(peak,nav);mdd=max(mdd,1-nav/peak)
  ledger.append((d,cash,nav,sum(to_pay.values())))
 return {'ret_pct':100*(nav-1),'mdd_pct':100*mdd,'bought_pct':100*bought,'buy_count':sum(x['side']=='buy' for x in actions),'sell_count':sum(x['side']=='sell' for x in actions)},actions,ledger

result=[]
for start,p,mode in product(['2025-12-26','2026-06-12'],['open','close'],['静态市盈率','滚动市盈率',None]):
 for pool in [('sh510050','sh510880'),('sh510880',)]:
  row,ac,ld=sim(start,p,pool,mode)
  result.append(dict(start=start,end=end,price=p,mode=mode or '每月照投',tickers='+'.join(pool),**row))
  if mode=='静态市盈率':
   with open(f'bank_valuation_{start}_{p}_{len(pool)}_signals.csv','w') as f:
    w=csv.DictWriter(f,list(ac[0]));w.writeheader();w.writerows(ac)
with open('bank_valuation_results.csv','w',encoding='utf-8-sig') as f:
 w=csv.DictWriter(f,list(result[0]));w.writeheader();w.writerows(result)
for r in result:
 if r['price']=='open':print(r)
