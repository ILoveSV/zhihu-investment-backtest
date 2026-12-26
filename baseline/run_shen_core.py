"""A reader's four-sleeve model; weights and product codes are not the author's."""
import csv
from replay_model import *
from datetime import date
from itertools import product
SRC='https://www.zhihu.com/question/2048362934636749986/answer/2049797508826675042'
L=['sh513500','sh510880','sh511520','sh518880']
def calc(start,pc,cap,gold_weekly):
 ds=[d for d in cal if start<=d<='2026-12-25']
 ym=cal[cal.index(start)-1]
 weeks=[d for d in ds if date.fromisoformat(d).weekday()==3]
 gold={d:cap/(4*len(weeks)) for d in weeks}
 cash=1.;nav=[];qty=defaultdict(float);rec=defaultdict(float); peak=1.;maxdd=0.
 for d in ds:
  cash+=rec.pop(d,0)
  for c,u,pay in D[d]:
   if c in L: rec[pay]+=u*qty[c]
  target={c:cap/4 for c in L} if d==start else {}
  if gold_weekly:
   target.pop('sh518880',None)
   if d in gold:target['sh518880']=gold[d]
  for c,a in target.items():
   price=prices(c,d,pc)
   assert price
   qty[c]+=a/(price*(1+.0005));cash-=a
  mark=cash+sum(qty[c]*prices(c,d,'close') for c in L)+sum(rec.values())
  peak=max(peak,mark);maxdd=max(maxdd,1-mark/peak)
  nav.append((d,cash,mark))
 return {'start':start,'end':ds[-1],'fill':pc,'risky_and_bond_cap':cap,'gold_buys':'weekly' if gold_weekly else 'first_day','ret_pct':100*(mark-1),'mdd_pct':maxdd*100,'source':SRC},nav
out=[]
for phase,cap,weekly in product(['open','close'],[.5,.55,.6], [True,False]):
 r,nav=calc('2026-06-16',phase,cap,weekly)
 out.append(r)
 if cap==.6:
  with open(f'shen_core_{phase}_{weekly}_nav.csv','w') as f:
   w=csv.writer(f);w.writerow(['date','cash','nav']);w.writerows(nav)
  print(r)
with open('shen_core_results.csv','w') as f:
 w=csv.DictWriter(f,list(out[0]));w.writeheader();w.writerows(out)
