from replay_model import *
from datetime import date
from itertools import product
from math import floor
FUND='sz159922'
END='2026-12-25'
STARTS=('2025-12-26','2026-06-12')
FEE=.0005
BUDGET=500000
LOT=100
SOURCE='https://www.sohu.com/a/390777378_551174'

def sim(start,fill,mode,weekday=3,lot=LOT):
    days=[d for d in cal if start<=d<=END]
    signal_days=[d for d in days[:-1] if date.fromisoformat(d).weekday()==weekday]
    fills={cal[cal.index(d)+1]:(i,d) for i,d in enumerate(signal_days,1)}
    tranche=BUDGET/len(fills)
    shares=0
    cash=BUDGET
    paid=defaultdict(float); peak=BUDGET; mdd=0; orders=[]; navs=[]
    for d in days:
        cash+=paid.pop(d,0)
        for c,v,pay in D[d]:
            if c==FUND:paid[pay]+=v*shares
        if d in fills:
            i,y=fills[d]
            ref=prices(FUND,y,'close')
            px=prices(FUND,d,fill)
            if not ref or not px:raise ValueError((d,y))
            if mode=='value_average':
                guess=i*tranche-shares*ref
                signed=int(guess/ref/lot)*lot
            else:
                guess=tranche
                signed=floor(tranche/(px*(1+FEE))/lot)*lot
            executed=min(signed,floor((cash+1e-8)/(px*(1+FEE))/lot)*lot) if signed>0 else max(signed,-shares)
            gross=abs(executed)*px; fee=gross*FEE
            cash-=executed*px+fee
            shares+=executed
            orders.append([d,y,i*tranche,guess,ref,px,signed,executed,gross,fee,cash,shares])
        nav=cash+shares*prices(FUND,d,'close')+sum(paid.values())
        peak=max(peak,nav);mdd=max(mdd,1-nav/peak)
        navs.append([d,cash,shares,nav])
    return dict(start=start,end=END,fill=fill,mode=mode,signal_weekday=weekday,lot=lot,scheduled=len(fills),buy_count=sum(o[7]>0 for o in orders),sell_count=sum(o[7]<0 for o in orders),net_return_pct=(nav/BUDGET-1)*100,mdd_pct=mdd*100,ending_cash_pct=100*cash/BUDGET,source=SOURCE), orders, navs

def save(path,headers,records):
    with open(path,'w',encoding='utf-8-sig') as f:
        w=csv.writer(f);w.writerow(headers);w.writerows(records)
all=[]
for start,fill,mode,weekday in product(STARTS,('open','close'),('value_average','fixed'),(3,2,4)):
    r,o,n=sim(start,fill,mode,weekday); all.append(r)
    if weekday!=3:continue
    label=f'lige_{start}_{fill}_{mode}'
    save(label+'_orders.csv',['trade_date','signal_date','target_value','sizing_gap','prior_signal_close','fill_price','wanted_shares','filled_shares','gross','fee','cash','ending_shares'],o)
    save(label+'_nav.csv',['date','cash','shares','nav'],n)
    print(r)
save('lige_value_results.csv',list(all[0]),[list(r.values()) for r in all])
