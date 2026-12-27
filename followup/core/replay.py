"""ZH3088481 public-card replay; no order in a suspended auction or on cancelled legs."""
import csv
from bisect import bisect_right
from pathlib import Path
from math import floor

HERE=Path(__file__).resolve().parent
N,H,A,U,D,T,G='sh513100 sh513130 sz159601 sh513500 sz159201 sz159259 sh518850'.split()
ALL=(N,H,A,U,D,T,G)
# A null value preserves the position in units. Others not listed are closed.
CARDS=[
    ('2022-04-06',{N:33,H:33,A:34}),
    ('2024-07-09',{N:25,H:25,A:25,U:25}),
    ('2025-02-27',{N:25,H:25,A:25,U:25}),
    ('2025-07-24',{N:25,H:25,U:25,D:25}),
    ('2026-08-19',{N:None,D:None,U:27,H:0,T:17.88}),
    ('2026-08-24',{N:None,D:25,U:28,T:17}),
    ('2026-08-25',{N:25,D:25,U:25,T:15,G:10})]
ENTRIES=('2022-04-07','2025-07-25','2025-12-26','2026-06-12')


def read(name):
    with (HERE/name).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def write(name,cols,rows):
    with (HERE/name).open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(cols.split())
        for r in rows:
            assert len(r)==len(cols.split())
            w.writerow([round(x,10) if isinstance(x,float) else x for x in r])


Q={r['date']:r for r in read('prices.csv')}
DAYS=list(Q)
BLOCK={(r['date'],r['ticker'],r['phase']) for r in read('evidence/halts.csv')}
assert len(DAYS)==1148 and DAYS==sorted(DAYS) and DAYS[-1]=='2026-12-25'
assert not read('evidence/dividends.csv') and len(BLOCK)==154
assert all(sum(w.values())==100 for d,w in CARDS if None not in w.values())
source=(HERE.parents[1]/'dot记录/TopView_雪球三组合调仓.md').read_text().split('## 核心资产｜ZH3088481')[1].split('## 核心资产｜')[0]
assert [r[2:12] for r in source.splitlines() if r.startswith('| 20') and '取消' not in r]==[s for s,w in reversed(CARDS)]
assert source.count('（已取消）')==2


def plan(entry,model):
    initial=[x for x in CARDS if x[0]<entry][-1]
    assert None not in initial[1].values()
    schedule={entry:initial}
    for d,w in CARDS:
        t=DAYS[bisect_right(DAYS,d)]
        if t<=entry or model=='hold':
            continue
        if model=='reset':
            w=initial[1]
        if model=='complete' and None in w.values():
            continue
        if model=='pre_aug' and d>='2026-08-01':
            continue
        if model=='no_last' and d=='2026-08-25':
            continue
        if model=='stop_2024' and d>'2024-07-09':
            continue
        if model=='stop_feb' and d>'2025-02-27':
            continue
        schedule[t]=(d,w)
    return schedule


def simulate(entry,model,phase,variant):
    size=100 if variant=='lots' else 0
    initial=100000. if size else 1.
    fee={'free':0.,'double':.001}.get(variant,.0005)
    cash=high=initial
    dd=gross=fees=0.
    shares={k:0. for k in ALL}
    schedule=plan(entry,model)
    orders=[]
    history={}
    for i in range(DAYS.index(entry),len(DAYS)):
        d=DAYS[i]
        prev=DAYS[i-1]
        if d in schedule:
            signal,w=schedule[d]
            assert signal<d
            keys=[k for k in ALL if shares[k] or w.get(k)]
            fill=phase
            if phase=='fallback':
                fill='close' if any((d,k,'open') in BLOCK and w.get(k,0) is not None for k in keys) else 'open'
            fixed={k for k in keys if w.get(k,0) is None or (d,k,fill) in BLOCK}
            tradable=[k for k in keys if k not in fixed]
            prior={k:float(Q[prev][k+'_close']) for k in keys}
            # The first print after an intraday suspension is not an available 09:30 quote.
            marks={k:(prior[k] if (d,k,fill) in BLOCK else float(Q[d][k+'_'+fill])) for k in keys}
            amounts={k:shares[k]*marks[k] for k in keys}
            liquid=cash+sum(amounts[k] for k in tradable)
            frozen=sum(amounts[k] for k in fixed)
            total=liquid+frozen
            target=sum(w.get(k,0) for k in tradable)/100
            assert 0<target<=1.0000001
            if size:
                prior_nav=cash+sum(prior[k]*shares[k] for k in keys)
                to={k:floor(prior_nav*w.get(k,0)/100/prior[k]/size)*size for k in tradable}
                available=cash+sum(max(0,shares[k]-to[k])*marks[k]*(1-fee) for k in tradable)
                cost=sum(max(0,to[k]-shares[k])*marks[k]*(1+fee) for k in tradable)
                if cost>available:
                    for k in tradable:
                        if to[k]>shares[k]:
                            to[k]=shares[k]+size*floor((to[k]-shares[k])/size*available/cost)
            else:
                # Preserve omitted and suspended legs. Scale active targets only when cash is short.
                charge=0.
                for _ in range(12):
                    scale=min(total-charge,(liquid-charge)/target)
                    to={k:scale*w.get(k,0)/100/marks[k] for k in tradable}
                    charge=fee*sum(abs((to[k]-shares[k])*marks[k]) for k in tradable)
            for k in keys:
                old=shares[k]
                new=to.get(k,old)
                value=(new-old)*marks[k]
                charge=abs(value)*fee
                status=('unreported' if w.get(k,0) is None else 'halt' if k in fixed else 'target')
                assert k not in fixed or new==old
                if size:
                    assert new%size==0
                if abs(value)>1e-12:
                    assert (d,k,fill) not in BLOCK
                    assert not (k==A and d.startswith('2023-12'))
                cash-=value+charge
                gross+=abs(value)
                fees+=charge
                shares[k]=new
                orders.append([entry,model,phase,variant,signal,d,fill,k,status,w.get(k,0),marks[k],old,new,value,charge])
            assert cash>=-1e-7 and min(shares.values())>=0
            cash=max(0.,cash)
        nav=cash+sum(q*float(Q[d][k+'_close']) for k,q in shares.items() if q)
        history[d]=nav
        high=max(high,nav)
        dd=max(dd,1-nav/high)
    # Independently sum contributions for each security.
    parts={k:0. for k in ALL}
    for r in orders:
        k=r[7]
        parts[k]+=r[-2]*(float(Q[DAYS[-1]][k+'_close'])/r[10]-1)/initial*100
    ret=(nav/initial-1)*100
    assert abs(sum(parts.values())-fees*100/initial-ret)<1e-7
    return [entry,model,phase,variant,len(history),ret,dd*100,gross/initial*100,fees/initial*100,cash/initial*100],orders,history,parts


def main():
    results,ledger,attrs,nav=[],[],[],{}
    for entry in ENTRIES:
        models=['cards','hold','reset','complete','no_last']
        if entry==ENTRIES[0]:
            models+=['stop_2024','stop_feb','pre_aug']
        for model in models:
            for phase in ('open','close','fallback'):
                for variant in ('base','lots','free','double'):
                    r,orders,h,parts=simulate(entry,model,phase,variant)
                    results.append(r)
                    if model=='cards' and variant=='base':
                        ledger.extend(orders)
                    if phase=='close' and variant=='base':
                        attrs.extend([[entry,model,k,v] for k,v in parts.items() if v])
                        if entry==ENTRIES[0]:
                            nav[model]=h
    write('results.csv','entry model phase variant sessions return_pct drawdown_pct turnover_pct fees_pct cash_pct_initial',results)
    write('orders.csv','entry model phase variant signal date fill ticker status target_pct mark old_units new_units signed_amount fee',ledger)
    write('attribution.csv','entry model ticker gross_pp',attrs)
    write('daily.csv','date '+' '.join(nav),([d,*[s[d] for s in nav.values()]] for d in DAYS[1:]))
    print(len(results),'scenarios',len(ledger),'order or frozen-position rows')
    for e in ENTRIES:
        print(e)
        for phase in ('close','open','fallback'):
            print(phase,' '.join(f'{r[1]} {r[5]:.3f}/{r[6]:.2f}' for r in results
                                 if r[0]==e and r[2]==phase and r[3]=='base'))


if __name__=='__main__':
    main()
