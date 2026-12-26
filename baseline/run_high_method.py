"""Published principles only. Product selection, reader profile and timing are analytical assumptions."""
from replay_model import *
from itertools import product

BANK_SOURCE='https://zhuanlan.zhihu.com/p/1939733414694614543'
WINDOWS=['2025-12-26','2026-06-12']
rows=[]
for start,period,age,bond in product(WINDOWS,['open','close'],[25,30,45],['sh511520','cash']):
 equity=(100-age)/100
 w={'sh510300':equity}
 if bond!='cash':w[bond]=1-equity
 y=cal[cal.index(start)-1]
 r=run({y:w},start=start,period=period)
 rows.append(dict(account='银行螺丝钉',method='100减年龄_初始配置后持有',assumed_age=age,equity='sh510300',defensive=bond,price=period,source=BANK_SOURCE,**r))
fields=['account','method','assumed_age','equity','defensive','start','end','price','return_pct','mdd_pct','trades','turnover_pct','source']
with open('high_method_results.csv','w',encoding='utf-8-sig') as f:
 out=csv.DictWriter(f,fields,extrasaction='ignore')
 out.writeheader();out.writerows(rows)
for r in rows:
 if r['assumed_age']==30:print(r['start'],r['price'],r['defensive'],round(r['return_pct'],4),round(r['mdd_pct'],4))
