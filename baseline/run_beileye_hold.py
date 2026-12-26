"""Named product illustration, not follow-account replay; original post 2021-07-14 after close."""
import pandas as pd
q=pd.read_csv('quotes/sz159783.csv').set_index('date')
rows=[]
for start in ['2021-07-15','2025-12-26','2026-06-12']:
 x=q.loc[start:'2026-12-25']
 assert len(x)>100 and x.iloc[0].volume>0
 for side in ['open','close']:
  y=x.close/(x.iloc[0][side]*(1+.0005))
  v=pd.Series([1.,*y])
  rows.append(dict(start=start,end=x.index[-1],fill=side,first_price=x.iloc[0][side],last_price=x.iloc[-1].close,daily_marks=len(x),return_pct=100*(v.iloc[-1]-1),mdd_pct=100*(1-(v/v.cummax()).min())))
pd.DataFrame(rows).to_csv('beileye_hold_results.csv',index=False)
