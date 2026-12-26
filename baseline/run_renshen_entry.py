"""2025-10-17 人神共奋 publicly authored lump-sum entry rule, not a personal account."""
import pandas as pd
FEE=.0005
END=pd.Timestamp('2026-12-25')
STOCK='sh510300'
BOND='sh511360'
def load(name):
 return pd.read_csv('quotes/'+name+'.csv',parse_dates=['date']).set_index('date').sort_index()
ix=load('csi300_price_index')
q={s:load(s) for s in (STOCK,BOND)}
divs=pd.read_csv('cash_dividends.csv',parse_dates=['ex','pay'])
# Subsequent trading after signal; source explicitly says four quarterly tranches, not a daily switch.
def run(start,n,fill,kind,end=END):
 end=pd.Timestamp(end)
 start=pd.Timestamp(start)
 prior=ix.loc[ix.index<start].iloc[-1]
 trailing=ix.close.loc[:prior.name].tail(n)
 assert len(trailing)==n
 gap=prior.close/trailing.mean()-1
 four=kind=='always_quarter' or (kind=='rule' and gap>.1)
 days=q[STOCK].loc[start:end].index
 assert start in days and end in days and days.isin(q[BOND].index).all()
 cut={days[days>=t][0] for i in range(1,4) if len(days[days>=(t:=start+pd.DateOffset(months=3*i))])}
 shares=bond=0.
 dividends=0.
 nav=[1.]
 orders=[]
 for day in days:
  for a in divs[(divs.code==STOCK)&(divs.ex==day)].itertuples():
   dividends+=shares*float(a.cash)
  ep=q[STOCK].at[day,fill]; bp=q[BOND].at[day,fill]
  if day==start:
   shares=(.25 if four else 1)/(ep*(1+FEE))
   bond=.75/(bp*(1+FEE)) if four else 0.
   orders.append(f'{day.date()}: buy equity {(.25 if four else 1):.2f} of budget')
  if four and day in cut:
   sold=min(bond,.25/(q[BOND].at[start,fill]*(1+FEE)))
   bond-=sold; shares+=sold*bp*(1-FEE)/(ep*(1+FEE))
   orders.append(f'{day.date()}: rotate one bond sleeve')
  nav.append(shares*q[STOCK].at[day,'close']+bond*q[BOND].at[day,'close']+dividends)
 v=pd.Series(nav)
 return dict(start=start.date(),end=end.date(),lookback=n,fill=fill,scenario=kind,prev_day=prior.name.date(),prev_close=prior.close,mean=trailing.mean(),ratio=gap,entry_mode='four' if four else 'one',return_pct=100*(v.iloc[-1]-1),mdd_pct=100*(1-(v/v.cummax()).min()),orders='; '.join(orders))
rows=[run(d,n,f,k) for d in ['2025-12-26','2026-06-12'] for n in [240,250,252] for f in ['open','close'] for k in ['rule','lump','always_quarter']]
pd.DataFrame(rows).to_csv('renshen_entry_results.csv',index=False)
print(pd.DataFrame(rows).query('lookback == 250').to_string(index=False))

# Prespecified robustness: first session of Jan to Jun 2026, six calendar months each,
# marked at the first session on or after the six-month anniversary.
rolling=[]
for mo in pd.date_range('2026-01-01','2026-06-01',freq='MS'):
 d=q[STOCK].index[q[STOCK].index>=mo][0]
 end=q[STOCK].index[q[STOCK].index>=d+pd.DateOffset(months=6)][0]
 for fill in ['open','close']:
  for k in ['rule','lump','always_quarter']:
   rolling.append(run(d,250,fill,k,end=end))
rd=pd.DataFrame(rolling)
rd.to_csv('renshen_rolling_results.csv',index=False)
print(rd.pivot(index=['start','end','fill','ratio'],columns='scenario',values='return_pct').round(4))
