import csv,itertools,json
from pathlib import Path
from replay_model import *
from run_allweather import known_halts
from run_sany import weekly,H

def compiled_etf():
 t={x['date']:{} for x in read_csv('allweather_sources.csv') if x['status']=='usable'}
 for x in read_csv('allweather_weights.csv'):
  if x['date'] in t and x['strict_target_weight']:t[x['date']][x['ticker']]=float(x['strict_target_weight'])
 return t

def events_only(t):
 out={}; last=None
 for d,w in sorted(t.items()):
  if w != last:
   out[d]=w
   last=w
 return out

rows=[]
for s,p in itertools.product(['2025-12-26','2026-06-12'],['open','close']):
 start_prev=cal[cal.index(s)-1]
 names={'white':(white_targets(),set()),'sany':(weekly(s),H),'sany_fixed':(weekly(s,control=True),H),'CSI300_ETF':({start_prev:{'sh510300':1}},set())}
 if s=='2026-06-12':
  t=compiled_etf()
  names['allweather']=(t,known_halts)
  names['allweather_fixed']=({start_prev:t[start_prev]},known_halts)
 for key,(t,h) in names.items():
  for fee in [0,.0005,.001]:
   label=f'{key}_{s}_{p}'
   r=run(t,s,fee=fee,period=p,blocked=h,log=f'{label}_nav.csv' if fee==.0005 else None,order_log=f'{label}_orders.csv' if fee==.0005 else None)
   rows.append(dict(account=key,price=p,fee_bp=fee*10000,**r))
 fixed={'sh510310':.4,'sh513500':.4,'sh511090':.2}
 for width in (.01,.05):
  key='sany_rule_threshold_'+str(int(width*100))+'pp'
  label=f'{key}_{s}_{p}'
  res=run({start_prev:fixed},s,fee=.0005,period=p,blocked=H,threshold=(fixed,width),log=label+'_nav.csv',order_log=label+'_orders.csv')
  rows.append(dict(account=key,price=p,fee_bp=5,**res))
 for key,t in [('white_changes_only',white_targets())]:
  t=events_only({d:w for d,w in t.items() if d>=start_prev})
  rows.append(dict(account=key,price=p,fee_bp=5,**run(t,s,fee=.0005,period=p)))
json.dump(rows,open('audit_results.json','w'),indent=2)
fields=['account','start','end','price','fee_bp','return_pct','mdd_pct','trades','turnover_pct']
with open('audit_results.csv','w') as f:
 w=csv.DictWriter(f,fields,extrasaction='ignore');w.writeheader();w.writerows(rows)
