"""Published 2025-07 Quantide rule, audit and a retail long-flat implementation; not creator account."""
import numpy as np
import pandas as pd
def data(path):
 return pd.read_csv('quotes/'+path+'.csv',parse_dates=['date']).set_index('date').sort_index()
p=data('sse_price_index').close
q=data('sh510210')
FEE=.0005
STARTS=['2025-12-26','2026-06-12']
END='2026-12-25'
def llt(price,a):
 x=price.to_numpy()
 y=np.array(x,dtype=float)
 for t in range(2,len(x)):
  y[t]=(a-a*a/4)*x[t]+a*a/2*x[t-1]-(a-3*a*a/4)*x[t-2]+2*(1-a)*y[t-1]-(1-a)**2*y[t-2]
 return pd.Series(y,index=price.index)
def sign(y):
 k=np.arange(-2,3)
 return np.sign(y.rolling(5).apply(lambda x: np.dot(k,x),raw=True))
def score(v):
 v=pd.Series(v)
 return 100*(v.iloc[-1]-1),100*(1-(v/v.cummax()).min())
def portfolio(s,start,side):
 asset=q.loc[start:END]
 target=s.shift(1).reindex(asset.index)
 assert target.notna().all()
 d=0; shares=0.;cash=1.; trades=0; prev=0; v=[1.]
 for day,x in asset.iterrows():
  intent=.5 if target[day]>0 else 0
  if intent!=prev and x.volume>0 and x.high>x.low:
   price=x[side]
   if intent>0:
    shares=.5*cash/price/(1+FEE)
    cash-=shares*price*(1+FEE)
   elif shares:
    cash+=shares*price*(1-FEE);shares=0.
   trades+=1
   prev=intent
  d+=bool(shares)
  v.append(cash+shares*x.close)
 return (*score(v),trades,d)
rows=[]
for label,trend in [('LLT .05',llt(p,.05)),('LLT d20',llt(p,2/21)),('LLT d10',llt(p,2/11)),('LLT .17 text example',llt(p,.17)),('LLT d5 actual',llt(p,2/6)),('MA30',p.rolling(30).mean()),('Static 50%',None)]:
 s=sign(trend) if trend is not None else pd.Series(1.,index=p.index)
 for st in STARTS:
  for side in ['open','close']:
   res=portfolio(s,st,side)
   rows.append([label,st,side,'ETF attainable long/flat',*res])
  if trend is not None:
   for lag in [0,1]:
    formal=(1 + .5*(s.shift(lag)*p.pct_change()).loc[st:END]).cumprod()
    rows.append([label,st,'close','index long/short '+('same-day LOOKAHEAD' if lag==0 else 'lagged theoretical'),*score([1.,*formal]),None,None])
t=pd.DataFrame(rows,columns=['method','start','fill','mode','return_pct','mdd_pct','trades','days_long'])
t.to_csv('quantide_llt_results.csv',index=False)
print(t[t.method.isin(['LLT .05','MA30','Static 50%'])].round(4).to_string(index=False))
