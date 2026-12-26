import csv,itertools,json
from collections import defaultdict
from replay_model import *
def write(path,keys,rows):
 w=csv.DictWriter(open(path,'w'),fieldnames=keys);w.writeheader();w.writerows(rows)
article={}
for r in read_csv('first21.psv') if False else []:pass
for l in open('first21.psv'):
 d,t,j,*_=l.strip().split('|');article['2026-'+d]=(t,j)
for path in ['hold21-64.txt','hold65-127.txt','hold-extra.txt']:
 for l in open(path):
  d,j,*_=l.strip().split();article['2026-'+d]=('',j)
cash={r['date']:r for r in read_csv('cash_check.csv')+read_csv('cash_manual.csv')}
positions=defaultdict(dict)
for r in read_csv('positions_crosscheck.csv'):
 d=r['date']; c=r['ticker']
 if c and (c not in positions[d] or float(r['score'])>float(positions[d][c]['score'])):positions[d][c]=r
def targets(mode='strict'):
 out={}; ledger=[];rows=[]
 for d,(t,j) in sorted(article.items()):
  r=cash[d];v=float(r['published_market_value']);c=float(r['cash']);a=float(r['total'])
  pos={k:float(x['matched_market_value']) for k,x in positions[d].items()};s=sum(pos.values())
  gap=(s-v)/a
  status='usable'
  if not pos:status='carry_stale_or_unreadable'
  elif abs(gap)>.002:status='carry_holdings_cash_mismatch'
  if status=='usable' or (mode in ['normalize_partial','by_total'] and pos):
   if mode=='by_total':exposure=min(s/a,1.)
   else:exposure=1-c/a
   out[d]={k:x/s*exposure for k,x in pos.items()} if s else {}
  for k,x in pos.items():
   rows.append(dict(date=d,url='https://zhuanlan.zhihu.com/p/'+j,ticker=k,published_market_value=x,strict_target_weight=out.get(d,{}).get(k,''),status=status))
  ledger.append(dict(date=d,time=t,url='https://zhuanlan.zhihu.com/p/'+j,reported_total=a,reported_invested=v,reported_cash=c,transcribed_invested=round(s,2),gap_pct=round(gap*100,6),status=status))
 if mode=='strict':
  write('allweather_sources.csv',list(ledger[0]),ledger)
  write('allweather_weights.csv',list(rows[0]),rows)
 return out,ledger
known_halts={
 ('2026-12-25','sh513100','open'),('2026-12-25','sz159509','open'),
 ('2026-12-17','sh513100','close'),('2026-12-24','sh513100','close')}
known_halts |= EXTRA_HALTS
if __name__=='__main__':
 s='2026-06-12';e='2026-12-25'
 results=[]
 for mode in ['strict','normalize_partial','by_total']:
  t,l=targets(mode)
  print(mode,len(t),'of',len(l),[(r['date'],r['gap_pct']) for r in l if r['status']!='usable'])
  for p,f in itertools.product(['open','close'],[0,.0005,.001]):
   x=run(t,s,e,f,p,known_halts,log='allweather_'+p+'.csv' if mode=='strict' and f==.0005 else None)
   y={**x,'fee_bp':f*10000,'mode':mode,'price':p};results.append(y);print(y)
 json.dump(results,open('allweather_results.json','w'),indent=2)
