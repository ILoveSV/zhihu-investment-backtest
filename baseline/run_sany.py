import bisect,itertools,json
from replay_model import *
def weekly(start='2026-06-12',mode='strict',control=False):
 out={};src=[]; initial=None
 for l in reversed(open('sany_weekly.txt').readlines()):
  n,d,t,pe,j,*w=l.split()
  d='2025-'+d[3:] if d.startswith('25-') else '2026-'+d
  residual=w.pop() if len(w)==4 else 'C'
  q=dict(zip(['sh510310','sh513500','sh511090'],[float(x)/100 for x in w]))
  if sum(q.values())>1:q={c:x/sum(q.values()) for c,x in q.items()}
  not_spec=1-sum(q.values())
  if residual=='A' or residual=='U' and mode=='proxy_a50':
   q['sh512550']=not_spec
  i=bisect.bisect(cal,d)
  if i==len(cal):break
  prev=cal[i-1]
  src.append([n,d,t,pe,'https://zhuanlan.zhihu.com/p/'+j,*w,residual,cal[i]])
  if residual=='U' and mode=='strict':continue
  if cal[i]<=start:initial=q
  else:out[prev]=q
 if initial is not None:out[cal[cal.index(start)-1]]=initial
 if control:
  out={cal[cal.index(start)-1]:{'sh510310':.4,'sh513500':.4,'sh511090':.2}}
 if mode=='strict' and start=='2026-06-12' and not control:
  z=csv.writer(open('sany_sources.csv','w'));z.writerow(['edition','visible_date','time','publication_or_edit','url','e_funds_CSI300_pct','bosera_SP500_pct','CGB30y_pct','residual_missing_or_512550','next_trading_day']);z.writerows(src)
 return out
H={(d,'sh513500','open') for d in ('2026-12-11','2026-12-18','2026-12-21','2026-12-22','2026-12-23','2026-12-24','2026-12-25')}
H |= EXTRA_HALTS
out=[]
for s,mode,p in itertools.product(['2026-06-12','2025-12-26'],['strict','proxy_a50','cash','frozen'],['open','close']):
 t=weekly(s,mode,mode=='frozen')
 r=run(t,s,fee=.0005,period=p,blocked=H,log=f'sany_{s}_{p}.csv' if mode=='strict' else None)
 r.update(mode=mode,price=p,targets=len(t));out.append(r); print(r)
json.dump(out,open('sany_results.json','w'),indent=2)
