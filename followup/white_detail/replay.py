"""Public ledger diagnostics, shadow allocation backtest and sensitivity analysis. Offline."""
from pathlib import Path
from decimal import Decimal as D
from statistics import median
import csv
import io
import sys

H = Path(__file__).resolve().parent
R = H.parents[1]
START, END = '2024-10-10','2026-08-07'
CASH = {'888880','204001','131810'}


def read(name):
    with (H/name).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def save(name,header,rows):
    buf = io.StringIO()
    w = csv.writer(buf,lineterminator='\n')
    w.writerow(header.split())
    for row in rows:
        assert len(row)==len(header.split())
        w.writerow([round(x,8) if isinstance(x,float) else x for x in row])
    if '--check' in sys.argv:
        assert (H/name).read_bytes()==buf.getvalue().encode(), name
    else:
        (H/name).write_bytes(buf.getvalue().encode())


assets = {r['date']:D(r['assets_yuan']) for r in read('../white_nav/ledger.csv')}
cash = {r['date']:r for r in read('cash.csv')}
pos = {d:{} for d in cash}
for y in range(2023,2027):
    for r in read(f'holdings{y}.csv'):
        d,c = r['date'],r['code']
        assert c not in pos[d]
        pos[d][c] = (D(r['shares']),D(r['value']))
check, targets = [],{}
for d in cash:
    p = pos[d]
    amount = D(cash[d]['available'])
    marked = sum(x[1] for c,x in p.items() if c not in CASH)
    repo = sum(p[c][0]*100 for c in ('204001','131810') if c in p)
    residual = assets[d]-amount-marked-repo
    count = cash[d]['count']
    check.append([d,len(p),count,amount,marked,repo,assets[d],residual])
    if abs(residual)<D('.005'):
        targets[d] = {c:float(v/assets[d]) for c,(n,v) in p.items() if c not in CASH and v}
        assert sum(targets[d].values())<=1+1e-10
assert len(pos)==738 and len(targets)==656
assert [r[-1] for r in check if r[0]=='2024-10-08']==[D('1067186.55')]
save('balance.csv','date parsed listed available marked_funds repo_estimate total residual',check)
dates=[d for d in assets if '2024-09-26'<=d<=END]
assert len(dates)==451
days=dates[dates.index(START):]
assert len(days)==446 and all(d in targets for d in dates[4:])
prior=dict(zip(dates[1:],dates))
bars={d:{} for d in dates}
for j in range(1,7):
    for r in read(f'bars{j}.csv'):
        for k in r:
            if k.endswith('_open'):
                c=k[:6]
                o,h,l,cl,vol=[float(r[c+'_'+a]) for a in ('open','high','low','close','volume')]
                assert 0<l<=min(o,cl)<=max(o,cl)<=h and vol>=0
                bars[r['date']][c] = (o,h,l,cl,vol)
assert all(len(q)==24 for q in bars.values())
div,split={},{}
for r in read('events.csv'):
    d,c=r['effective'],r['code']
    if r['type']=='split':
        split[d,c]=float(r['amount'])
    else:
        div[d,c]=float(r['amount']),r['pay']
assert len(split)==1 and len(div)==11
halt={(r['published'],r['code']) for r in read('hits.csv') if '估值' not in r['title']}
assert len(halt)==19 and ('2026-01-30','162411') in halt
marks=0
for d in dates:
    for c,(q,v) in pos[d].items():
        if c not in CASH:
            assert q*D(str(bars[d][c][3]))==v
            marks+=1
assert marks==831

# Restate pre-existing shares at today's close. No inference about prices of intraday trades.
old=[]
for d in dates[1:]:
    y=prior[d]
    if y not in targets:
        continue
    pnl=0.
    for c in targets[y]:
        qty,value=pos[y][c]
        pnl+=float(qty)*(bars[d][c][3]*split.get((d,c),1.)+div.get((d,c),(0.,))[0])-float(value)
    actual=float(assets[d]-assets[y])
    old.append([d,y,actual,pnl,actual-pnl,100*sum(targets[y].values())])
save('overnight.csv','date prior reported_pnl prior_shares_to_close residual prior_funds_pct',old)


def draw(path):
    high=path[0]; dd=0
    for v in path:
        high=max(high,v)
        dd=max(dd,1-v/high)
    return 100*dd


def run(first,last,phase='open',fee=.0005,rule='ledger',lot=0,strict=False,lag=1,record=False):
    a,b=dates.index(first),dates.index(last)
    qty={}
    cash=peak=capital=100000.
    path=[capital]
    unpaid={}
    turnover=fees=dividends=0.
    traded=orders=blocked=0
    history=[]; conflicts=[]
    for i in range(a,b+1):
        d=dates[i]; y=dates[i-1]
        book=bars[d]
        for c,n in qty.items():
            if (d,c) in div:
                amount,pay=div[d,c]
                dividends+=n*amount
                unpaid[pay]=unpaid.get(pay,0)+n*amount
            qty[c]=n*split.get((d,c),1)
        cash+=unpaid.pop(d,0)
        target=targets[dates[i-lag]] if i-lag>=4 else {}
        if rule=='market':
            target={'510300':1.} if i==a else None
        if rule=='initial':
            target=target if i==a else None
        cost=buys=sells=0.
        if target is not None:
            codes=sorted(set(qty)|set(target))
            px={}; reason={}
            for c in codes:
                o,h,l,cl,vol=book[c]
                p=o if phase=='open' else cl
                ref=(bars[y][c][3]-div.get((d,c),(0.,))[0])/split.get((d,c),1.)
                if (d,c) in halt and phase=='open':
                    reason[c]='suspension'
                    p=ref
                if not vol:
                    reason[c]='no_volume'
                px[c]=p
            nav=cash+sum(unpaid.values())+sum(px[c]*n for c,n in qty.items())
            delta={}
            for c in codes:
                o,h,l,cl,vol=book[c]
                ref=(bars[y][c][3]-div.get((d,c),(0.,))[0])/split.get((d,c),1.)
                goal=nav*target.get(c,0)/px[c]
                if lot:
                    goal=int(goal/lot)*lot
                diff=goal-qty.get(c,0)
                if abs(diff*px[c])<1e-7:
                    continue
                if h==l and (px[c]-ref)*diff>0:
                    reason[c]='locked'
                if strict and abs(px[c]/ref-1)>=.099 and (px[c]-ref)*diff>0:
                    reason.setdefault(c,'stress')
                if c in reason:
                    blocked+=1
                    conflicts.append([first,phase,d,c,reason[c],diff*px[c]])
                else:
                    delta[c]=diff
            for c,diff in delta.items():
                if diff<0:
                    sells-=diff*px[c]
                    qty[c]+=diff
                    if qty[c]<1e-8:
                        del qty[c]
                    orders+=1
            cash+=sells*(1-fee)
            need=sum(dn*px[c] for c,dn in delta.items() if dn>0)
            scale=min(1,cash/(need*(1+fee))) if need>0 else 0.
            for c,diff in delta.items():
                if diff<=0:
                    continue
                add=max(0,diff*scale)
                if lot:
                    add=int((add+1e-9)/lot)*lot
                if add*px[c]>1e-7:
                    qty[c]=qty.get(c,0)+add
                    buys+=add*px[c]
                    orders+=1
            cash-=buys*(1+fee)
            cost=(buys+sells)*fee
            turnover+=(buys+sells)/nav
            fees+=cost
            traded+=int(buys+sells>1e-7)
        assert cash>=-1e-6
        value=cash+sum(unpaid.values())+sum(n*book[c][3] for c,n in qty.items())
        path.append(value)
        if record:
            history.append([d,float(assets[d]/assets[prior[first]]),value/capital,cash,buys,sells,cost,sum(unpaid.values())])
    metrics=[100*(value/capital-1),draw(path),traded,orders,blocked,turnover*100,fees,dividends]
    return metrics,history,conflicts


def main():
    rows=[]; alerts=[]
    for first,last in [(START,END),('2025-01-02','2025-12-31'),('2025-08-08',END),
                       ('2026-01-05',END),('2026-02-09',END)]:
        ds=dates[dates.index(prior[first]):dates.index(last)+1]
        book=[float(assets[d]/assets[ds[0]]) for d in ds]
        for phase in ('open','close'):
            for scenario,kw in [('base',{}),('free',dict(fee=0)),('fee10',dict(fee=.001)),
                                ('round_lot',dict(lot=100)),('extra_lag',dict(lag=2)),
                                ('stress',dict(strict=True)),('initial',dict(rule='initial')),
                                ('market',dict(rule='market'))]:
                record=first==START and scenario=='base'
                m,history,conflicts=run(first,last,phase=phase,record=record,**kw)
                rows.append([first,last,len(ds)-1,phase,scenario,100*(book[-1]-1),draw(book),*m])
                if record:
                    save(f'path_{phase}.csv','date report_nav simulated_nav cash buys sells fees receivable',history)
                    alerts+=conflicts
    save('results.csv','first last sessions fill scenario report_pct report_mdd_pct return_pct mdd_pct '
         'trade_days orders blocked turnover_pct fees_yuan dividends_yuan',rows)
    save('blocked.csv','first fill date code reason attempted_yuan',alerts)
    windows=[]
    for length in [134,242]:
        for phase in ('open','close'):
            data=[]
            for i in range(len(days)-length+1):
                start,end=days[i],days[i+length-1]
                base=run(start,end,phase)[0][0]
                zero=run(start,end,phase,fee=0)[0][0]
                market=run(start,end,phase,rule='market')[0][0]
                report=float(100*(assets[end]/assets[prior[start]]-1))
                data.append([base,zero,market,report,base-market,base-report])
            for name,v in zip(('base','free','market','report','base_minus_market','base_minus_report'),zip(*data)):
                windows.append([length,phase,name,len(v),sum(x>0 for x in v),min(v),median(v),max(v)])
    save('rolling.csv','length fill measure total positive min_pct median_pct max_pct',windows)
    print('PASS',len(rows),'scenarios,',marks,'fund marks,',len(alerts),'blocked orders in full base paths')


if __name__=='__main__':
    main()
