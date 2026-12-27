"""Offline replay of two effective daily targets in ZH2311028."""
import csv
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path
from math import floor

HERE=Path(__file__).resolve().parent
HIGH=HERE.parent/'highdiv'
M,S,W,F='sz002714 sh601225 sz000858 sh510880'.split()
START,CHANGE,YEAR,HALF,END='2020-10-12','2025-07-15','2025-12-26','2026-06-12','2026-12-25'
TICKERS=(M,S,W,F)
CAP=100000.
FEE=.0005


def read(path):
    with path.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def save(name,header,rows):
    with (HERE/name).open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(header.split())
        for row in rows:
            assert len(row)==len(header.split())
            w.writerow([round(v,9) if isinstance(v,float) else v for v in row])


def inputs():
    source=(HERE.parents[1]/'dot记录/老倌慢谈_雪球一期二期调仓.md').read_text(encoding='utf-8')
    section=source.split('## 二期组合')[1]
    cards=[s for s in section.splitlines() if '→' in s and '已取消' not in s]
    assert len(cards)==3
    assert '2020.10.9 10:31:47 SZ002714 0→5 ' in cards[2]
    assert '2020.10.9 12:21:35 SZ002714 4.9→100 ' in cards[1]
    assert cards[0].startswith('2025.7.14') and all(t in cards[0] for t in
           ['SZ002714 100→0 ','SH601225 0→50 ','SZ000858 0→50 '])
    px={r['date']:{k:float(v) for k,v in r.items() if k!='date'}
        for r in read(HERE/'prices.csv')}
    days=list(px)
    assert len(days)==1510 and days==sorted(days) and days[-1]==END
    assert [days[bisect_right(days,x)] for x in ('2020-10-09','2025-07-14')]==[START,CHANGE]
    for r in read(HIGH/'prices.csv'):
        d=r['date']
        if d>='2025-07-14':
            for k in (S,W):
                for phase in ('open','close'):
                    col=k+'_'+phase
                    px[d][col]=float(r[col])
    actions=defaultdict(list)
    for r in read(HERE/'actions.csv'):
        actions[r['record']].append((M,r['ex'],r['pay'],float(r['cash']),float(r['extra_shares'])))
    for table in (HIGH/'evidence/dividends.csv',HIGH/'benchmark.csv'):
        for r in read(table):
            if r['ticker'] in (S,W,F):
                record=days[days.index(r['ex'])-1]
                actions[record].append((r['ticker'],r['ex'],r['pay'],float(r['cash']),0.))
    seen=set()
    for d,events in actions.items():
        for k,ex,pay,rate,extra in events:
            assert d==days[days.index(ex)-1] and pay>=ex and pay in px
            assert (k,ex) not in seen and rate>0
            seen.add((k,ex))
    assert len(seen)==19
    assert actions['2021-06-02']==[(M,'2021-06-03','2021-06-03',1.461,.4)]
    assert all(k+'_'+phase in px[d] and px[d][k+'_'+phase]>0
               for d in days for phase in ('open','close')
               for k in (TICKERS if d>=CHANGE else [M,F]))
    return px,days,actions


PX,DAYS,ACTIONS=inputs()


def schedule(start,model):
    if model=='hold':
        return {start:{M:1.}}
    if model=='etf':
        return {start:{F:1.}}
    next_target={'both':{S:.5,W:.5},'coal':{S:1.},'liquor':{W:1.}}[model]
    if start==START:
        return {START:{M:1.},CHANGE:next_target}
    return {start:next_target}


def replay(start,model,phase,fee=FEE,lot=0,switch=None):
    plan=schedule(start,model)
    ix=DAYS.index(start)
    peak=cash=CAP
    drawdown=0.
    peakdate=high=low=start
    units=dict.fromkeys(TICKERS,0.)
    flow=dict.fromkeys(TICKERS,0.)
    dividends=dict.fromkeys(TICKERS,0.)
    pending=[]
    due=[]
    orders,events,nav,parts=[],[],[],[]
    for i in range(ix,len(DAYS)):
        d=DAYS[i]
        q=PX[d]
        for k,record,ex,pay,n,rate,extra in pending:
            if ex==d:
                amount=n*rate
                dividends[k]+=amount
                due.append((pay,amount))
                # The cash is per OLD share, then the same record generates the extra shares.
                units[k]+=n*extra
                events.append([model,phase,k,record,ex,pay,n,rate,amount,n*extra])
        cash+=sum(x for day,x in due if day<=d)
        due=[(day,x) for day,x in due if day>d]
        receivable=sum(x for _,x in due)
        if d in plan:
            when=switch if switch and d==CHANGE else phase
            target=plan[d]
            assert abs(sum(target.values())-1)<1e-12
            active={k for k,n in units.items() if n}|set(target)
            for k in active:
                previous=PX[DAYS[i-1]][k+'_close']
                assert 0<q[k+'_'+when] and abs(q[k+'_'+when]/previous-1)<.099
            for k,n in units.copy().items():
                if n:
                    assert k==M and d==CHANGE and start==START and k not in target
                    value=n*q[k+'_'+when]
                    stamp=value*(.001 if d<'2023-08-28' else .0005)
                    commission=value*fee
                    cash+=value-commission-stamp
                    flow[k]-=value
                    orders.append([model,phase,d,k,q[k+'_'+when],-n,-value,commission,stamp,cash])
                    units[k]=0.
            budget=cash
            for k,w in target.items():
                price=q[k+'_'+when]
                n=budget*w/(price*(1+fee))
                if lot:
                    # Nominal prior-close lot order, capped by the actual leg budget.
                    forecast=budget*w/(PX[DAYS[i-1]][k+'_close']*(1+fee))
                    n=lot*floor(min(n,forecast)/lot)
                value=n*price
                commission=fee*value
                flow[k]+=value
                cash-=value+commission
                units[k]=n
                assert cash>=-1e-7
                orders.append([model,phase,d,k,price,n,value,commission,0.,max(0.,cash)])
        for k,ex,pay,rate,extra in ACTIONS[d]:
            if units[k]:
                pending.append((k,d,ex,pay,units[k],rate,extra))
        wealth=cash+receivable+sum(n*q[k+'_close'] for k,n in units.items() if n)
        nav.append(wealth)
        if wealth>peak:
            peak,peakdate=wealth,d
        if 1-wealth/peak>drawdown:
            drawdown,high,low=1-wealth/peak,peakdate,d
    assert not due
    commissions=sum(row[-3] for row in orders)
    stamps=sum(row[-2] for row in orders)
    for k in TICKERS:
        if flow[k] or units[k]:
            pnl=units[k]*PX[END][k+'_close']-flow[k]
            parts.append([start,model,phase,k,pnl,dividends[k],(pnl+dividends[k])*100/CAP])
    assert abs(CAP+sum(r[4]+r[5] for r in parts)-commissions-stamps-wealth)<1e-6
    result=[start,model,phase,fee,lot,len(nav),len(orders),commissions,stamps,sum(dividends.values()),
            cash,wealth,(wealth/CAP-1)*100,drawdown*100,high,low]
    return result,nav,orders,events,parts


def main():
    results,orders,events,parts,carry,daily=[],[],[],[],[],{}
    for phase in ('open','close'):
        for fee,lot in [(FEE,0),(FEE,100),(0.,0)]:
            for start in (START,CHANGE,YEAR,HALF):
                for model in ('both','hold','etf','coal','liquor'):
                    row,path,o,e,a=replay(start,model,phase,fee,lot)
                    results.append(row)
                    if fee and not lot:
                        parts+=a
                        if start==START and model in ('both','hold','etf'):
                            orders+=o
                            events+=e
                            daily[model+'_'+phase]=path
                            if model=='both':
                                assert len(e)==11 and abs(o[1][5]+o[0][5]*1.4)<1e-7
                                for day in (YEAR,HALF):
                                    prev=path[DAYS.index(day)-2]
                                    carry.append([phase,day,prev,path[-1],(path[-1]/prev-1)*100])
    assert len(results)==120
    cross=[]
    for opening in ('open','close'):
        for change in ('open','close'):
            row,path,ar,ev,_=replay(START,'both',opening,switch=change)
            assert abs(ar[0][5]*1.4+ar[1][5])<1e-7
            cross.append([opening,change,ar[0][4],ar[1][4],ar[2][4],ar[3][4],row[-5],row[-4]])
    save('times.csv','entry switch muyuan_buy muyuan_sell coal_buy liquor_buy end_value return_pct',cross)
    # Rebuild holdings and NAV solely from trade and entitlement rows.
    for name,path in daily.items():
        model,phase=name.split('_')
        pos=dict.fromkeys(TICKERS,0.)
        cash=CAP
        for day,nav in zip(DAYS[1:],path):
            for row in events:
                if row[:2]==[model,phase] and row[4]==day:
                    pos[row[2]]+=row[9]
                    cash+=row[8]  # NAV includes any receivable
            for row in orders:
                if row[:3]==[model,phase,day]:
                    pos[row[3]]+=row[5]
                    cash-=sum(row[6:9])
            assert abs(nav-cash-sum(v*PX[day][k+'_close'] for k,v in pos.items() if v))<1e-6
    save('results.csv','start model fill fee lot sessions orders commissions stamp dividends end_cash '
         'end_value return_pct mdd_pct peak trough',results)
    save('orders.csv','model fill date symbol price shares_delta gross commission stamp cash',orders)
    save('credits.csv','model fill symbol record ex pay old_shares per_share amount new_shares',events)
    save('attribution.csv','start model fill symbol price_pnl dividends gross_pp',parts)
    save('daily.csv','date '+' '.join(daily),zip(DAYS[1:],*daily.values()))
    save('carry.csv','fill first previous_close end_value return_pct',carry)
    # Independent identity: a single original share receives the first dividend
    # once, then 1.4 times each future dividend and the terminal raw price.
    cashflows=read(HERE/'actions.csv')
    per_original=float(cashflows[0]['cash'])+1.4*sum(float(r['cash']) for r in cashflows[1:])
    for phase in ('open','close'):
        q=CAP/(PX[START][M+'_'+phase]*(1+FEE))
        assert abs(daily['hold_'+phase][-1]-q*(per_original+1.4*PX[END][M+'_close']))<1e-6
    print('Verified',len(results),'simulations and',len(events),'credits')


if __name__=='__main__':
    main()
