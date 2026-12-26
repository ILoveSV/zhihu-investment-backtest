"""Retrospective sensitivity only; Sep 2026 reference does not establish pre-window availability."""
import contextlib,io
with contextlib.redirect_stdout(io.StringIO()):
 from run_quantide_llt import pd,p,portfolio
rows=[]
for start in ['2025-12-26','2026-06-12','2026-09-02']:
 for short,long in [(8,24),(5,20)]:
  s=p.rolling(short).mean()-p.rolling(long).mean()
  for fill in ['open','close']:
   rows.append([start,short,long,fill,*portfolio(s,start,fill)])
r=pd.DataFrame(rows,columns=['start','fast','slow','fill','return_pct','mdd_pct','trades','days_long'])
r.to_csv('ao_ma_illustration.csv',index=False)
print(r.round(3).to_string(index=False))
