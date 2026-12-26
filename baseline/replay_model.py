from collections import defaultdict
from pathlib import Path
import csv,math,re
def read_csv(name):return list(csv.DictReader(open(name)))
P={p.stem:{a['date']:a for a in read_csv(p)} for p in Path('quotes').glob('*.csv')}
cal=sorted(P.get('sh510300',{}))
EXTRA_HALTS={(r['date'],r['ticker'],r['phase']) for r in read_csv('additional_halts.csv')} if Path('additional_halts.csv').exists() else set()
D=defaultdict(list)
if Path('cash_dividends.csv').exists():
 for row in read_csv('cash_dividends.csv'):
  D[row['ex']].append((row['code'],float(row['cash']),row['pay']))
# Split ratios multiply existing share count on the event date, leaving value intact except real market move.
S={'2026-07-21':{'sh588200':3}}
if Path('splits.csv').exists():
 for row in read_csv('splits.csv'):S.setdefault(row['date'],{})[row['code']]=float(row['new_per_old'])
def pct(a):return (a-1)*100
def prices(code,date,period):
 d=P[code].get(date)
 if d and d.get(period):
  x=float(d[period])
  return x if x>0 else None
def run(targets,start='2026-06-12',end='2026-12-25',fee=.0005,period='open',blocked=None,log=None,order_log=None,threshold=None):
 assert start in cal and end in cal
 blocked=blocked or set()
 ts=set(x for v in targets.values() for x in v)
 if threshold is not None: ts |= set(threshold[0])
 assert ts<=P.keys(),ts-P.keys()
 dollars=1.0;shares=defaultdict(float);receiv=defaultdict(float); prev_day={}; navs=[]; turnover=0; trades=0; orders=[]; peak=1.;mdd=0.; skipped=[]
 def spot(c,dt,f):return prices(c,dt,f)
 for day in cal[:cal.index(start)]:
  for c in ts:
   if v:=spot(c,day,'close'):prev_day[c]=v
 for i in range(cal.index(start),cal.index(end)+1):
  d=cal[i]; y=cal[i-1]
  dollars+=receiv.pop(d,0)
  for c,v,pay in D[d]:
   inc=v*shares[c]
   if pay>d:receiv[pay]+=inc
   else:dollars+=inc
  for c,ratio in S.get(d,{}).items():
   shares[c]*=ratio
   if c in prev_day:prev_day[c]/=ratio
  quote={c:(spot(c,d,period) or prev_day.get(c,0.0)) for c in ts}
  nav=dollars+sum(shares[c]*quote[c] for c in ts)+sum(receiv.values())
  t=targets.get(y)
  # Threshold is evaluated after the previous close, before seeing the current fill.
  if t is None and i>cal.index(start) and threshold is not None:
   ideal, width = threshold
   if any(abs(shares[c]*getprior/last_nav-w)>width for c,w in ideal.items() if (getprior:=last_marks.get(c)) is not None):t=ideal
  buys=sells=0.
  if t is not None:
   assert sum(t.values()) <= 1.00001
   delta={c:nav*t.get(c,0.)-shares[c]*quote[c] for c in ts}
   def executable(c):
    if not spot(c,d,period) or not quote[c] or (d,c,period) in blocked:return False
    b=P[c][d];p=prev_day.get(c)
    if p and float(b.get('high',0))==float(b.get('low',-1)) and (quote[c]-p)*delta[c]>0:return False
    return True
   for c in sorted(ts):
    v=delta[c]
    if abs(v)>1e-10 and not executable(c):skipped.append((d,c,period,round(v,6)))
    if v<-1e-10 and executable(c):
     shares[c]+=v/quote[c];dollars+=-v*(1-fee);sells-=v
     if order_log:orders.append([d,y,c,'sell',quote[c],-v/quote[c],-v,-v*fee])
   wish={c:v for c,v in delta.items() if v>1e-10 and executable(c)}
   required=sum(wish.values())*(1+fee)
   scale=min(1.,max(0.,dollars)/required) if required else 0.
   for c,v in wish.items():
    fill=v*scale
    shares[c]+=fill/quote[c];dollars-=fill*(1+fee);buys+=fill
    if order_log and fill>1e-10:orders.append([d,y,c,'buy',quote[c],fill/quote[c],fill,fill*fee])
   assert dollars>-1e-8,(d,dollars)
  for c in ts:
   if v:=spot(c,d,'close'):prev_day[c]=v
  close=dollars+sum(shares[c]*prev_day[c] for c in ts if shares[c])+sum(receiv.values())
  last_marks=prev_day.copy();last_nav=close
  peak=max(peak,close);mdd=max(mdd,1-close/peak)
  trades+=bool(buys+sells>1e-10)
  turnover+=(buys+sells)/nav
  navs.append([d,y if t is not None else '',round(close,12),round(dollars,12),round(buys,12),round(sells,12),round(sum(receiv.values()),12)])
 if order_log:
  w=csv.writer(open(order_log,'w'));w.writerow(['date','signal_bucket','ticker','side','price','units','gross','cost']);w.writerows(orders)
 if log:
  w=csv.writer(open(log,'w'));w.writerow(['date','signal_date','nav','cash','buys','sells','dividend_receivables']);w.writerows(navs)
 return {'return_pct':pct(close),'mdd_pct':mdd*100,'trades':trades,'turnover_pct':turnover*100,'blocked':skipped,'start':start,'end':end}
W=dict(zip('ABCDEFGHIJKLMNOPQ','sh588000 sz159915 sz159949 sz159967 sh510500 sh512100 sh510300 sh510050 sz159781 sz159901 sh588200 sh518880 sz159981 sh563300 sz162411 sz164824 sz159985'.split()))
def white_targets():
 return {r['date']:{W[k]:int(v)/100 for k,v in re.findall(r'([A-Q])(\d+)',r['tag'])} for r in read_csv('white_signals.csv') if r['tag']!='?'}
