"""Replay disclosed Xueqiu model portfolios. No network and no changes to the upstream snapshots."""
from collections import defaultdict
from bisect import bisect_right
from pathlib import Path
from math import floor
import csv

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
FEE=.0005
TOP='ZH3487590'
PERM='ZH3342661'
CLASSIC='ZH3564089'
CARDS={
    TOP:[
        ('2025-06-30',{'sz159201':10,'sh511090':15,'sh513500':20,'sh511260':25,'sh518880':30}),
        ('2026-01-29',{'sz159201':10,'sh511090':15,'sh513500':25,'sh511260':20,'sh518880':30}),
        ('2026-08-24',{'sh518880':25,'sh511260':25,'sh513500':30,'sh515450':20}),
        ('2026-08-25',{'sh518880':20,'sh511260':25,'sh513500':30,'sh515450':25})],
    PERM:[(d,{'sz159338':25,'sh511090':25,'sh511360':25,'sh518880':25})
          for d in ('2024-11-04','2025-01-03','2025-02-24','2025-02-28','2025-03-03',
                    '2025-04-01','2025-10-13','2025-12-31','2026-07-01')],
    CLASSIC:[(d,{'sz159338':60,'sh511090':40}) for d in ('2026-01-05','2026-07-01')]
}


def read(p):
    with (HERE/p).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def write(p,fields,rows):
    with (HERE/p).open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(fields.split())
        for r in rows:
            assert len(r)==len(fields.split())
            w.writerow([round(x,9) if isinstance(x,float) else x for x in r])


prices={r['date']:r for r in read('prices.csv')}
days=list(prices)
assert len(days)==523 and days==sorted(days) and days[-1]=='2026-12-25'
halts={(r['date'],r['ticker'],r['phase']) for r in read('evidence/halts.csv')}
divs=defaultdict(list)
for r in read('evidence/dividends.csv'):
    assert r['ex']<r['pay'] and r['ex'] in prices and r['pay'] in prices
    divs[r['ex']].append((r['ticker'],float(r['cash']),r['pay']))
assert len(halts)==35 and sum(map(len,divs.values()))==13


def events(code,kind):
    cards=CARDS[code]
    original=cards[0][1]
    assert all(sum(w.values())==100 for d,w in cards)
    adj={days[bisect_right(days,d)]:(d,w) for d,w in cards}
    first=min(adj)
    assert len(adj)==len(cards)
    if kind=='cards':
        return adj
    if kind=='hold':
        return {first:adj[first]}
    if kind=='old_target':
        return {d:(s,original) for d,(s,w) in adj.items()}
    if kind=='calendar':
        out={first:adj[first]}
        for i,d in enumerate(days):
            if d>first and d[5:7] in ('01','07') and d[:7]!=days[i-1][:7]:
                out[d]=('calendar',original)
        return out
    if code==TOP and kind in ('jan_only','skip_last'):
        return dict(list(adj.items())[:2 if kind=='jan_only' else 3])
    raise ValueError(kind)


def execute(positions,cash,weights,px,fee,prior_px=None,lot=0):
    # Cash distributions are disposable only after payment. Allocate liquid wealth.
    before={k:q*px[k] for k,q in positions.items()}
    liquid=cash+sum(before.values())
    if prior_px is None:
        # Solve transaction cost and the post-fee target simultaneously.
        invest=liquid
        for _ in range(12):
            invest=liquid-fee*sum(abs(invest*weights.get(k,0)/100-v) for k,v in before.items())
        after={k:invest*weights.get(k,0)/100/px[k] for k in before}
    else:
        prior=cash+sum(q*prior_px[k] for k,q in positions.items())
        lots={k:floor(prior*weights.get(k,0)/100/prior_px[k]/lot) for k in before}
        after={k:n*lot for k,n in lots.items()}
        # Sell first. Throttle purchases to contemporaneously available cash, pro rata.
        proceeds=cash+sum(max(q-after[k],0)*px[k]*(1-fee) for k,q in positions.items())
        need=sum(max(after[k]-q,0)*px[k]*(1+fee) for k,q in positions.items())
        if need>proceeds:
            for k,q in positions.items():
                if after[k]>q:
                    after[k]=q+lot*floor((after[k]-q)/lot*proceeds/need)
    orders={k:(after[k]-positions[k])*px[k] for k in positions}
    cash-=sum(orders.values())+fee*sum(map(abs,orders.values()))
    assert cash>-1e-7 and min(after.values())>=0
    assert abs(max(0,cash)+sum(v*px[k] for k,v in after.items())+
               fee*sum(map(abs,orders.values()))-liquid)<1e-7
    return after,max(cash,0.),orders


def replay(code,kind,phase,variant,override=None):
    schedule=override if override is not None else events(code,kind)
    stocks=sorted(set().union(*(set(w) for s,w in schedule.values())))
    pos={k:0. for k in stocks}
    lot=100 if variant=='lot100' else 0
    fee={'zero':0,'double':.001}.get(variant,FEE)
    start=100000. if lot else 1.
    cash=start
    receive=defaultdict(float)
    history={}
    ledger=[]
    for i,d in enumerate(days):
        if d<min(schedule):
            continue
        prev=days[i-1]
        px=lambda k,t,field:float(prices[t][k+'_'+field])
        current={k:px(k,d,phase) for k in stocks}
        prior={k:px(k,prev,'close') for k in stocks}
        before=dict(pos)
        div={k:0. for k in stocks}
        for k,rate,pay in divs.get(d,[]):
            if k in pos:
                div[k]=rate*pos[k]
                receive[pay]+=div[k]
        cash+=receive.pop(d,0.)
        fees=traded=0.
        if d in schedule:
            signal,w=schedule[d]
            assert signal=='calendar' or signal<d
            pos,cash,orders=execute(pos,cash,w,current,fee,prior if lot else None,lot)
            for k,amount in orders.items():
                if abs(amount)<1e-12:
                    continue
                assert (d,k,phase) not in halts
                assert not (d=='2026-02-02' and k=='sh518880' and amount<0)
                if lot:
                    assert pos[k]%lot==0
                ledger.append([code,kind,phase,variant,signal,d,k,w.get(k,0),
                               current[k],before[k],pos[k],amount,abs(amount)*fee])
            traded=sum(map(abs,orders.values()))
            fees=traded*fee
        close={k:px(k,d,'close') for k in stocks}
        nav=cash+sum(receive.values())+sum(q*close[k] for k,q in pos.items())
        components={k:before[k]*(current[k]-prior[k])+pos[k]*(close[k]-current[k])+div[k]
                    for k in stocks}
        prev_nav=history[prev][0] if prev in history else start
        assert abs(prev_nav+sum(components.values())-fees-nav)<1e-7
        history[d]=(nav,traded,fees,components,div)
    # Reconstruct terminal wealth directly from cashflows and end prices.
    assert not receive
    total=start+sum(r[-2]*(close[r[6]]/r[8]-1)-r[-1] for r in ledger)+sum(sum(v[4].values()) for v in history.values())
    assert abs(total-nav)<1e-7
    return start,history,ledger,stocks


def measure(history,start,begin):
    ds=[d for d in history if d>=begin]
    opening=history[days[days.index(ds[0])-1]][0] if ds[0]>min(history) else start
    high=opening
    dd=0.
    fees=gross=0.
    attribution=defaultdict(float)
    income=defaultdict(float)
    for d in ds:
        nav,t,f,components,div=history[d]
        fees+=f
        gross+=t
        high=max(high,nav)
        dd=max(dd,1-nav/high)
        for k in components:
            attribution[k]+=components[k]*100/opening
            income[k]+=div[k]*100/opening
    r=(nav/opening-1)*100
    assert abs(sum(attribution.values())-fees/opening*100-r)<1e-7
    return [ds[0],ds[-1],len(ds),r,100*dd,100*gross/opening,100*fees/opening,sum(income.values())],attribution,income


def main():
    results,orders,attrs,series=[],[],[],{}
    primary={}
    for code in CARDS:
        kinds=['cards','hold','calendar']
        if code==TOP:
            kinds+=['old_target','jan_only','skip_last']
        for kind in kinds:
            for phase in ('open','close'):
                for variant in ('base','lot100','zero','double'):
                    key=[code,kind,phase,variant]
                    start,hist,ledger,stocks=replay(*key)
                    if variant=='base' and phase=='open':
                        series[code+'_'+kind]={d:x[0] for d,x in hist.items()}
                    if variant in ('base','lot100'):
                        orders.extend(ledger)
                    for window,d in (('full',min(hist)),('year','2025-12-26'),
                                     ('half','2026-06-12'),('common','2026-01-06')):
                        if min(hist)>d:
                            continue
                        metrics,attribution,income=measure(hist,start,d)
                        results.append([*key,window,*metrics])
                        if variant=='base':
                            attrs.extend([*key[:3],window,k,attribution[k],income[k]] for k in stocks)
                        if window=='full' and variant=='base' and phase=='open':
                            primary[code,kind]=metrics[3]
    assert primary[PERM,'cards']!=primary[PERM,'hold']
    write('results.csv','id model fill variant window first last days return_pct mdd_pct gross_traded_pct fees_pct dividends_pct',results)
    write('orders.csv','id model fill variant signal execution ticker weight_pct price old_units new_units signed_cash_value fee',orders)
    write('contributions.csv','id model fill window ticker contribution_pp of_which_cash_dividend_pp',attrs)
    write('daily.csv','date '+' '.join(series),([d,*[s.get(d,'') for s in series.values()]] for d in days[1:]))
    print(len(results),'slices',len(orders),'nonzero orders in base/lot scenarios')
    for k,r in primary.items():
        print(*k,round(r,4))


if __name__=='__main__':
    main()
