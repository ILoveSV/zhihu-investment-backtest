"""Offline reproduction of the four visible ZH2175663 allocations."""
import csv
import re
from bisect import bisect_right
from math import floor
from pathlib import Path

HERE=Path(__file__).resolve().parent
D,A,M,W=CODES=('sh601888','sh600009','sh600519','sz000858')
CARDS=[
    ('2020-04-20',{D:.50,A:.50}),
    ('2021-05-20',{D:1.}),
    ('2025-05-08',{M:.90,W:.10}),
    ('2025-07-14',{M:.50,W:.50})]
INITIAL=1_000_000.
END='2026-12-25'


def read(name):
    with (HERE/name).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def save(name,header,rows):
    with (HERE/name).open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(header.split())
        w.writerows(rows)


PX={r['date']:{k:float(x) for k,x in r.items() if k!='date' and x}
    for r in read('prices.csv')}
DATES=list(PX)
FILL=[DATES[bisect_right(DATES,d)] for d,w in CARDS]
assert FILL==['2020-04-21','2021-05-21','2025-05-09','2025-07-15']
assert DATES==sorted(DATES) and DATES[-1]==END
GAPS=[d for d,p in PX.items() if A+'_close' not in p]
assert len(GAPS)==11 and all('2021-06-10'<=d<='2021-06-24' for d in GAPS[:10])
assert GAPS[-1]=='2022-04-08' and set(GAPS).isdisjoint(FILL)
ACTIONS=read('dividends.csv')
assert len({(r['code'],r['ex']) for r in ACTIONS})==len(ACTIONS)==23
for r in ACTIONS:
    assert DATES[DATES.index(r['ex'])-1]==r['record'] and r['pay']>=r['ex']
    assert r['pay'] in DATES


def replay(start,case,schedule,phase,fee=.0005,lot=0):
    lag=sorted(schedule)
    assert lag[0]==start and set(lag)<=set(DATES)
    cash=peak=INITIAL
    stamps=comm=turnover=drawdown=0.
    peakdate=pk=trough=start
    holdings={k:0. for k in CODES}
    mark,record,due={},[],[]
    dividends={k:0. for k in CODES}
    flow={k:0. for k in CODES}
    orders,nav,distributions=[],[],[]
    for d in DATES[DATES.index(start):]:
        p=PX[d]
        # Entitlement was locked at the record date's close.
        for r,qty in record:
            if r['ex']==d:
                k=r['code']
                credit=qty*float(r['per_share'])
                dividends[k]+=credit
                due.append((r['pay'],credit))
                distributions.append([phase,k,r['record'],d,r['pay'],round(qty,8),
                                      r['per_share'],round(credit,6)])
        cash+=sum(x for day,x in due if day<=d)
        due=[(day,x) for day,x in due if day>d]
        owed=sum(x for day,x in due)
        if d in schedule:
            target=schedule[d]
            assert abs(sum(target.values())-1)<1e-12
            active=[k for k in CODES if k in target or holdings[k]>0]
            assert all(k+'_'+phase in p for k in active),('untradable',d,active)
            price={k:p[k+'_'+phase] for k in active}
            old={k:holdings[k]*price[k] for k in active}
            budget=cash+sum(old.values())  # receivables are not spendable
            stamp=.001 if d<'2023-08-28' else .0005
            # Solve for assets net of proportional costs at the execution price.
            net=budget
            for _ in range(20):
                orders_cash={k:target.get(k,0.)*net-old[k] for k in active}
                net=budget-sum(abs(v)*fee+max(-v,0.)*stamp for v in orders_cash.values())
            desired={k:net*target.get(k,0.)/price[k] for k in active}
            if lot:
                desired={k:floor(x/lot)*lot for k,x in desired.items()}
            for k in sorted(active,key=lambda k:desired[k]-holdings[k]):
                qty=desired[k]-holdings[k]
                if abs(qty)<1e-10:
                    continue
                value=qty*price[k]
                c=abs(value)*fee
                tax=max(-value,0.)*stamp
                comm+=c
                stamps+=tax
                turnover+=abs(value)
                cash-=value+c+tax
                flow[k]+=value
                holdings[k]=desired[k]
                orders.append([phase,d,k,target.get(k,0.),price[k],round(qty,8),round(value,6),
                               round(c,6),round(tax,6),round(max(0,cash),6)])
                assert cash>=-1e-6
        for r in ACTIONS:
            if r['record']==d and holdings[r['code']]>0:
                record.append((r,holdings[r['code']]))
        for k in CODES:
            if k+'_close' in p:
                mark[k]=p[k+'_close']
            elif holdings[k]:
                assert k==A and d in GAPS and k in mark
        wealth=cash+owed+sum(holdings[k]*mark[k] for k in CODES if holdings[k])
        nav.append(round(wealth,4))
        if wealth>peak:
            peak,peakdate=wealth,d
        if 1-wealth/peak>drawdown:
            drawdown,pk,trough=1-wealth/peak,peakdate,d
    attribution=[]
    for k in CODES:
        pnl=holdings[k]*mark[k]-flow[k]
        attribution.append([phase,k,round(pnl,6),round(dividends[k],6),
                            round((pnl+dividends[k])/INITIAL*100,6)])
    assert abs(sum(row[2]+row[3] for row in attribution)-comm-stamps-(wealth-INITIAL))<.00001
    assert not due
    result=[start,case,phase,fee,lot,len(nav),len(orders),round(turnover/INITIAL*100,5),
            round(comm,4),round(stamps,4),round(sum(dividends.values()),4),round(wealth,4),
            round((wealth/INITIAL-1)*100,6),round(drawdown*100,6),pk,trough]
    return result,nav,orders,distributions,attribution


def verify_cards():
    path=HERE.parents[1]/'dot记录/老倌慢谈_雪球低估修复与白酒调仓.md'
    table=path.read_text(encoding='utf-8').split('## 低估修复 ZH2175663')[1].split('## 白酒')[0]
    parsed=[]
    for line in table.splitlines():
        if not line.startswith('| 20') or '已取消' in line:
            continue
        d=line.split('|')[1].strip()[:10]
        if d>END:
            continue
        target={k.lower():float(w)/100 for k,w in re.findall(
            r'((?:SH|SZ)[0-9]{6}) [0-9.]+→([0-9.]+)%',line) if float(w)>0}
        parsed.append((d,target))
    assert parsed==CARDS, 'Historical card list changed. Recheck the source.'


def main():
    verify_cards()
    results,ledger,credits,parts,daily=[],[],[],[],{}
    whole=dict(zip(FILL,[t for _,t in CARDS]))
    for phase in ['open','close']:
        for fee,lot in [(.0005,0),(.0005,100),(0.,0)]:
            for n,case in enumerate(['hold','through_2021','through_may','all'],1):
                schedule=dict(list(whole.items())[:n])
                row,series,orders,divs,attrs=replay(FILL[0],case,schedule,phase,fee,lot)
                results.append(row)
                if fee and not lot:
                    daily[phase+'_'+case]=series
                    if case=='all':
                        assert len(divs)==13
                        ledger+=orders
                        credits+=divs
                        parts+=attrs
            for start in ['2025-12-26','2026-06-12']:
                for case,t in [('latest_hold',CARDS[-1][1]),('old_90_10',CARDS[-2][1]),
                               ('moutai',{M:1.}),('wuliangye',{W:1.})]:
                    results.append(replay(start,case,{start:t},phase,fee,lot)[0])
    assert len(results)==72
    save('results.csv','start strategy fill fee lot sessions trades gross_traded_pct commission stamp '
         'dividends end_value return_pct mdd_pct peak trough',results)
    save('orders.csv','fill date code target price shares_delta amount commission stamp cash',ledger)
    save('credits.csv','fill code record ex pay shares per_share amount',credits)
    save('attribution.csv','fill code price_pnl dividends gross_pp',parts)
    save('daily.csv','date '+' '.join(daily),zip(DATES[1:],*daily.values()))
    carried=[]
    for label,path in daily.items():
        phase,case=label.split('_',1)
        for first in ('2025-12-26','2026-06-12'):
            i=DATES.index(first)-1
            begin=path[i-1]
            series=path[i:]
            peak=begin
            worst=0.
            for nav in series:
                peak=max(peak,nav)
                worst=max(worst,1-nav/peak)
            carried.append([phase,case,first,len(series),begin,series[-1],
                            round((series[-1]/begin-1)*100,6),round(100*worst,6)])
    save('carried.csv','fill strategy first sessions previous_close end_value return_pct mdd_pct',carried)
    # Check each main path from recorded orders and cash distributions.
    for phase in ('open','close'):
        cash=INITIAL
        holding={k:0. for k in CODES}
        marks={}
        for day,nav in zip(DATES[1:],daily[phase+'_all']):
            for row in ledger:
                if row[0]==phase and day==row[1]:
                    holding[row[2]]+=row[5]
                    cash-=row[6]+row[7]+row[8]
            cash+=sum(r[7] for r in credits if r[0]==phase and r[3]==day)
            for k in CODES:
                if k+'_close' in PX[day]:
                    marks[k]=PX[day][k+'_close']
            assert abs(cash+sum(holding[k]*v for k,v in marks.items())-nav)<.001
    print('Checked',len(results),'scenarios and',len(credits),'ex-date credits')


if __name__=='__main__':
    main()
