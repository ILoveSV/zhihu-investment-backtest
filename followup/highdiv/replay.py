"""Offline reader-side replay of the four visible ZH2323782 cards, plus benchmarks."""
from collections import defaultdict
from datetime import date
from calendar import monthrange
from bisect import bisect_right
from math import floor
from pathlib import Path
import csv

HERE=Path(__file__).resolve().parent
C,M,P,W,S,F='sh600585 sz000333 sh601318 sz000858 sh601225 sh510880'.split()
CARDS=[('2020-10-27',{C:1.}),('2021-05-18',{C:.39,M:.61}),
       ('2025-05-08',{M:.30,P:.70}),('2025-07-14',{M:.20,P:.20,W:.30,S:.30})]
ENTRIES=['2020-10-28','2021-05-19','2025-05-09','2025-07-15','2025-12-26','2026-06-12']


def read(filename):
    with (HERE/filename).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def save(filename,labels,rows):
    with (HERE/filename).open('w',encoding='utf8',newline='') as f:
        writer=csv.writer(f,lineterminator='\n')
        writer.writerow(labels.split())
        for row in rows:
            assert len(row)==len(labels.split())
            writer.writerow([round(x,10) if isinstance(x,float) else x for x in row])


Q={r['date']:r for r in read('prices.csv')}
days=list(Q)
assert days==sorted(days) and days[-1]=='2026-12-25'
source=(HERE.parents[1]/'dot记录/老倌慢谈_雪球自建组合与高股息调仓.md').read_text()
assert [s for s in reversed([d for d,w in CARDS])]==[l[2:12] for l in source.splitlines() if l.startswith('| 20') and l[6]=='-']
events=defaultdict(list)
actions=read('evidence/dividends.csv')+read('benchmark.csv')
assert len({(r['ticker'],r['ex']) for r in actions})==len(actions)==32
for r in actions:
    assert r['pay']>=r['ex'] and r['ex'] in Q
    events[r['ex']].append((r['ticker'],r['pay'],float(r['cash'])))


def schedule(entry,model):
    first=[p for p in CARDS if p[0]<entry][-1]
    if model=='etf':
        return {entry:('reference',{F:1.})}
    plan={entry:first}
    for sig,target in CARDS:
        day=days[bisect_right(days,sig)]
        if day<=entry or model=='hold':
            continue
        if model=='stop21' and sig>'2021-05-18':
            continue
        if model=='stop_may' and sig>'2025-05-08':
            continue
        plan[day]=(sig,target)
    if model=='equal':
        return {day:(sig,{k:1/len(w) for k in w}) for day,(sig,w) in plan.items()}
    return plan


def withholding(bought,sold):
    t=date.fromisoformat(bought)
    end=date.fromisoformat(sold)
    m=t.month%12+1
    y=t.year+(m==1)
    month=date(y,m,min(t.day,monthrange(y,m)[1]))
    # No model sale is close to a 1-month or 1-year holding boundary.
    return .2 if end<month else .1 if end<t.replace(year=t.year+1) else 0.


def simulate(entry,model,phase,variant,end=days[-1]):
    key=[entry,model,phase,variant]
    plan={t:x for t,x in schedule(entry,model).items() if t<=end}
    assets=sorted({k for _,w in plan.values() for k in w})
    lots=variant=='lots'
    fee={'free_commission':0.,'double_commission':.001}.get(variant,.0005)
    initial=100000. if lots else 1.
    peak=cash=initial
    dd=0.
    pending=defaultdict(float)
    positions={k:0. for k in assets}
    batches=defaultdict(list)
    navs={}
    orders,distributions=[],[]
    attrib={k:[0.]*5 for k in assets}  # price, dividends, trading expense, stamp, dividend withholding
    for i in range(days.index(entry),days.index(end)+1):
        d=days[i]
        prev=days[i-1]
        for k,pay,per in events.get(d,[]):
            units=positions.get(k,0.)
            if units==0:
                continue
            income=per*units
            attrib[k][1]+=income
            pending[pay]+=income
            for b in batches[k]:
                b[2]+=per
            distributions.append([*key,k,d,pay,units,per,income])
        cash+=pending.pop(d,0.)
        if d in plan:
            sig,weights=plan[d]
            assert sig=='reference' or sig<d
            keys=[k for k in assets if positions[k] or k in weights]
            px={k:float(Q[d][k+'_'+phase]) for k in keys}
            ref={k:float(Q[prev][k+'_close']) for k in keys}
            assert all(abs(px[k]/ref[k]-1)<.099 for k in keys)
            assert abs(sum(weights.values())-1)<1e-8
            old=positions.copy()
            available=cash+sum(px[k]*old[k] for k in keys)
            prev_nav=cash+sum(ref[k]*old[k] for k in keys)
            stamp=.001 if d<'2023-08-28' else .0005

            def divtax(k,n):
                if k==F or variant=='gross_div':
                    return 0.
                charge=0.
                for bought,count,per in batches[k]:
                    if n<=0:
                        break
                    charge+=min(n,count)*per*withholding(bought,d)
                    n-=count
                assert n<1e-7
                return charge

            def cost(k,n):
                q=old[k]-n
                return (abs(q)*px[k]*fee,max(q,0.)*px[k]*stamp if k!=F else 0.,divtax(k,q))

            if lots:
                target={k:100*floor(prev_nav*weights.get(k,0.)/ref[k]/100) for k in keys}
                proceeds=cash+sum((old[k]-target[k])*px[k]-sum(cost(k,target[k])) for k in keys if target[k]<old[k])
                buys=sum(max(target[k]-old[k],0)*px[k]*(1+fee) for k in keys)
                if buys>proceeds:
                    for k in keys:
                        if target[k]>old[k]:
                            target[k]=old[k]+100*floor((target[k]-old[k])/100*proceeds/buys)
            else:
                invest=available
                for _ in range(14):
                    target={k:invest*weights.get(k,0.)/px[k] for k in keys}
                    invest=available-sum(sum(cost(k,n)) for k,n in target.items())
            for k,n in target.items():
                comm,tax,withheld=cost(k,n)
                trade=(n-old[k])*px[k]
                cash-=trade+comm+tax+withheld
                if abs(trade)>1e-10:
                    orders.append([*key,sig,d,k,px[k],old[k],n,trade,comm,tax,withheld])
                if n>=old[k]:
                    if n>old[k]:
                        batches[k].append([d,n-old[k],0.])
                else:
                    left=old[k]-n
                    for b in batches[k]:
                        sold=min(b[1],left)
                        b[1]-=sold
                        left-=sold
                assert abs(sum(b[1] for b in batches[k])-n)<1e-7
                positions[k]=n
                attrib[k][0]-=trade
                for j,v in enumerate((comm,tax,withheld),2):
                    attrib[k][j]+=v
            assert cash>=-1e-7 and all(n>=0 for n in positions.values())
            cash=max(0.,cash)
        nav=cash+sum(pending.values())+sum(n*float(Q[d][k+'_close']) for k,n in positions.items() if n)
        peak=max(peak,nav)
        dd=max(dd,1-nav/peak)
        navs[d]=nav
    assert all(t>end for t in pending)
    for k,n in positions.items():
        attrib[k][0]+=n*float(Q[end][k+'_close'])
    gross,div,comm,stamp,dtax=[sum(x)*100/initial for x in zip(*attrib.values())]
    ret=(nav/initial-1)*100
    assert abs(ret-(gross+div-comm-stamp-dtax))<1e-7
    result=[*key,len(navs),ret,100*dd,gross,div,comm,stamp,dtax,cash/initial*100,len(distributions)]
    parts=[[*key,k,*[v*100/initial for v in arr]] for k,arr in attrib.items()]
    return result,orders,distributions,parts,navs


def main():
    rows,orders,income,attr,paths=[],[],[],[],{}
    for entry in ENTRIES:
        models=['cards','equal','etf']
        if entry<='2025-05-09':
            models.append('hold')
        if entry==ENTRIES[0]:
            models+=['stop21','stop_may']
        for model in models:
            for phase in ('open','close'):
                for variant in ('base','lots','gross_div','free_commission','double_commission'):
                    r,ledger,payments,components,hist=simulate(entry,model,phase,variant)
                    rows.append(r)
                    if variant=='base':
                        attr.extend(components)
                        if phase=='open' and entry==ENTRIES[0]:
                            paths[model]=hist
                            print(model,[round(v,3) for v in r[4:]])
                    if variant in ('base','lots') and model=='cards':
                        orders.extend(ledger)
                        income.extend(payments)
    save('results.csv','entry model phase variant days return_pct mdd_pct price_pp div_pp commission_pp stamp_pp withholding_pp cash_pct_initial income_count',rows)
    save('orders.csv','entry model phase variant signal date ticker price old_units new_units signed_amount commission stamp withholding',orders)
    save('payments.csv','entry model phase variant ticker ex pay units per_share gross',income)
    save('parts.csv','entry model phase variant ticker price_pp div_pp commission_pp stamp_pp withholding_pp',attr)
    save('daily.csv','date '+' '.join(paths),([d,*[h[d] for h in paths.values()]] for d in days[1:]))
    print(len(rows),'cases')


if __name__=='__main__':
    main()
