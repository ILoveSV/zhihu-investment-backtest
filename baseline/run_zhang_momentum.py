"""Out-of-platform comparator: Zhang's 20-day four-asset choice; causal weekly market fills."""
import pandas as pd
ASSETS=['sh510300','sh511010','sh513100','sh518880']
FEE=.0005
DIVS={
'sh510300':{'2026-01-19':(.123,'2026-01-27')},
'sh511010':{'2025-12-26':(.6542,'2025-12-31'),'2026-03-25':(.5715,'2026-03-30'),
'2026-06-25':(.8144,'2026-06-30'),'2026-09-18':(.6204,'2026-09-23'),'2026-12-22':(1.1084,'2026-12-25')}}
HALTS={('2026-12-25','sh513100','open'),('2026-12-17','sh513100','close'),('2026-12-24','sh513100','close')}
q={c:pd.read_csv(('quotes/' if c=='sh511010' else 'momentum_quotes/')+c+'.csv').set_index('date').sort_index() for c in ASSETS}
cal=q[ASSETS[0]].index
build=lambda f: pd.DataFrame({c:q[c][f].reindex(cal) for c in ASSETS})
cl=build('close').ffill(); adj=cl.copy()
for c, events in DIVS.items():
 for d,(v,_) in events.items():adj.at[d,c]+=v
rr=(adj/cl.shift(1)).fillna(1).cumprod().pct_change(20)
weekly=pd.Series(cal,index=cal).groupby(pd.to_datetime(cal).to_period('W-FRI')).last().to_list()
sig={cal[cal.get_loc(d)+1]:(d,rr.loc[d].idxmax()) for d in weekly[:-1] if rr.loc[d].notna().all()}
def sim(start,fill,model):
 cash=1.; sh={c:0. for c in ASSETS}; owed={};pending=None; nav=[1.];actions=[]; skipped=0
 days=cal[(cal>=start)&(cal<='2026-12-25')]
 for day in days:
  cash+=owed.pop(day,0.)
  for c,e in DIVS.items():
   if day in e:
    amt,pay=e[day];owed[pay]=owed.get(pay,0.)+amt*sh[c]
  if model=='weekly' and day in sig:
   sd,winner=sig[day];pending={winner:1.} if not sh[winner] else None
  if model=='static' and day==start:pending={c:.25 for c in ASSETS};sd='initial'
  if pending:
   need=(set(pending)|{c for c in ASSETS if sh[c]})
   def can(c):
    if day not in q[c].index or (day,c,fill) in HALTS:return False
    b=q[c].loc[day]
    return b.volume>0 and b.high>b.low
   if all(can(c) for c in need):
    for c in need:
     v=sh[c]*q[c].at[day,fill]
     cash+=v*(1-FEE);sh[c]=0.
    b=cash/(1+FEE)
    for c,w in pending.items():sh[c]=b*w/q[c].at[day,fill]
    cash=0.;actions.append([day,sd,'+'.join(pending)]);pending=None
   else:skipped+=1
  nav.append(cash+sum(owed.values())+sum(sh[c]*cl.at[day,c] for c in ASSETS))
 a=pd.Series(nav)
 pd.DataFrame(actions,columns=['fill_date','signal_day','allocation']).to_csv(f'momentum_{start}_{fill}_{model}_signals.csv',index=False)
 return [start,fill,model,len(days),len(actions),skipped,100*(a.iloc[-1]-1),100*(1-(a/a.cummax()).min())]
starts=['2025-12-29','2026-06-15']
out=pd.DataFrame([sim(s,f,m) for s in starts for f in ['open','close'] for m in ['weekly','static']],columns=['start','fill','mode','valuation_days','rebalance_events','halt_delays','return_pct','mdd_pct'])
out.to_csv('zhang_momentum_results.csv',index=False)
print(out.round(3).to_string(index=False))
