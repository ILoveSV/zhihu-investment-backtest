"""Offline test of ZH1900156. Unlisted early positions tracked only in a separate scenario."""
from pathlib import Path
from bisect import bisect_right
from math import floor
import csv
import re
import argparse

HERE=Path(__file__).resolve().parent
M,W,P='sh600519','sz000858','sh601318'
CODES=(M,W,P)
CAP=1_000_000.
END='2026-12-25'
YEAR,HALF='2025-12-26','2026-06-26'
FEE=.0005
CARDS=[
    ('2019-04-08',{P:.20,W:.50}),
    ('2019-04-09',{M:.40,W:.20}),
    ('2019-10-18',{P:.20,W:.36}),
    ('2019-11-05',{P:0.,M:.44,W:.56}),
    ('2020-03-02',{M:.20,W:.80}),
    ('2020-05-14',{M:.30,W:.70}),
    ('2021-06-11',{M:.50,W:.50}),
    ('2025-05-09',{M:.80,W:.20})]


def read(path):
    with path.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def save(name,header,rows):
    with (HERE/name).open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(header.split())
        for row in rows:
            assert len(header.split())==len(row)
            w.writerow([round(v,8) if isinstance(v,float) else v for v in row])


def inputs():
    path=HERE.parents[1]/'dot记录/老倌慢谈_雪球低估修复与白酒调仓.md'
    text=path.read_text(encoding='utf-8').split('## 白酒 ZH1900156')[1]
    listed=[]
    for line in text.splitlines():
        if line.startswith('| 20') and '取消' not in line:
            weights={k.lower():float(w)/100 for k,w in re.findall(
                r'((?:SH|SZ)\d+) [0-9.]+→([0-9.]+)%',line)}
            listed.append((line.split('|')[1].strip()[:10],weights))
    assert listed==CARDS
    quotes={r['date']:{k:float(v) for k,v in r.items() if k!='date' and v}
            for r in read(HERE/'prices.csv')}
    days=list(quotes)
    assert len(days)==1875 and days==sorted(days) and days[-1]==END
    for d in days:
        for k in CODES if d<='2019-11-06' else (M,W):
            assert min(quotes[d][k+'_open'],quotes[d][k+'_close'])>0
    actions=read(HERE/'dividends.csv')
    assert len({(r['code'],r['ex']) for r in actions})==len(actions)==25
    for r in actions:
        assert days[days.index(r['ex'])-1]==r['record'] and r['pay']>=r['ex']
    late=[r for r in read(HERE.parent/'repair/dividends.csv') if r['code'] in (M,W)]
    assert len(late)==7 and all(r in actions for r in late)
    return quotes,days,actions


PX,DAYS,ACTIONS=inputs()
FILLS=[DAYS[bisect_right(DAYS,d)] for d,w in CARDS]
assert FILLS==['2019-04-09','2019-04-10','2019-10-21','2019-11-06',
               '2020-03-03','2020-05-15','2021-06-15','2025-05-12']
START=FILLS[3]


def simulate(plan,case,phase,fee=FEE,lot=0):
    start=min(plan)
    units={k:0. for k in CODES}
    signed={k:0. for k in CODES}
    divs={k:0. for k in CODES}
    taxes=cost=dd=0.
    cash=peak=CAP
    peakday=high=low=start
    positions,book,credits,orders,nav=[],[],[],[],[]
    for i in range(DAYS.index(start),len(DAYS)):
        d=DAYS[i]
        p=PX[d]
        for r,n in positions:
            if r['ex']==d:
                k=r['code']
                value=n*float(r['per_share'])
                divs[k]+=value
                book.append((r['pay'],value))
                credits.append([case,phase,k,r['record'],d,r['pay'],n,float(r['per_share']),value])
        cash+=sum(x for pay,x in book if pay<=d)
        book=[(pay,x) for pay,x in book if pay>d]
        owed=sum(x for pay,x in book)
        if d in plan:
            weights=plan[d]
            # For incomplete cards the unmentioned shares remain fixed.
            active=[k for k in CODES if units[k] or weights.get(k,0)]
            price={k:p[k+'_'+phase] for k in active}
            assert all(abs(price[k]/PX[DAYS[i-1]][k+'_close']-1)<.099 for k in active)
            old={k:units[k]*price[k] for k in active}
            total=cash+sum(old.values())
            locked=sum(x for k,x in old.items() if k not in weights)
            assert sum(weights.values())<=1.0000001
            stamp=.001 if d<'2023-08-28' else .0005
            after=total
            for _ in range(20):
                base=min(after,(after-locked)/sum(weights.values()))
                amounts={k:(weights[k]*base if k in weights else old[k]) for k in active}
                delta={k:amounts[k]-old[k] for k in active}
                after=total-sum(abs(x)*fee+max(-x,0)*stamp for x in delta.values())
            for k in sorted(active,key=lambda k:delta[k]):
                if k not in weights:
                    continue
                target=amounts[k]/price[k]
                if lot:
                    target=lot*floor(target/lot)
                qty=target-units[k]
                if abs(qty)<1e-10:
                    continue
                value=qty*price[k]
                comm=abs(value)*fee
                duty=max(0,-value)*stamp
                cash-=value+comm+duty
                cost+=comm
                taxes+=duty
                signed[k]+=value
                units[k]=target
                assert cash>=-1e-5
                orders.append([case,phase,d,k,weights[k],price[k],qty,value,comm,duty,max(0,cash)])
        for r in ACTIONS:
            if r['record']==d and units[r['code']]:
                positions.append((r,units[r['code']]))
        wealth=cash+owed+sum(n*p[k+'_close'] for k,n in units.items() if n)
        nav.append(wealth)
        if wealth>peak:
            peak,peakday=wealth,d
        if 1-wealth/peak>dd:
            dd,high,low=1-wealth/peak,peakday,d
    assert not book and units[P]==0
    parts=[]
    for k in CODES:
        pnl=units[k]*PX[END].get(k+'_close',0)-signed[k]
        if pnl or divs[k]:
            parts.append([start,case,phase,k,pnl,divs[k],100*(pnl+divs[k])/CAP])
    assert abs(wealth-CAP-sum(row[-3]+row[-2] for row in parts)+cost+taxes)<1e-5
    summary=[start,case,phase,fee,lot,len(nav),len(orders),sum(divs.values()),cost,taxes,
             wealth,100*(wealth/CAP-1),dd*100,high,low]
    return summary,orders,credits,parts,nav


def models():
    complete=dict(zip(FILLS[3:],[w for _,w in CARDS[3:]]))
    yield 'follow',complete
    yield 'hold',{START:CARDS[3][1]}
    yield 'equal_hold',{START:{M:.5,W:.5}}
    yield 'equal_reset',{d:{M:.5,W:.5} for d in complete}
    yield 'old_mix_reset',{d:CARDS[3][1] for d in complete}
    for j,name in [(4,'stop_mar20'),(5,'stop_may20'),(6,'stop_jun21')]:
        yield name,{d:t for d,t in complete.items() if d<=FILLS[j]}
    yield 'partial',dict(zip(FILLS,[w for d,w in CARDS]))
    for start in (FILLS[-1],YEAR,"2026-06-12",HALF):
        for name,m in [('latest',.8),('equal_hold',.5),('moutai',1.),('wuliangye',0.)]:
            yield name,{start:{M:m,W:1-m}}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--daily",action="store_true",help="Also export daily.csv")
    args=parser.parse_args()
    results,orders,credits,parts,paths,carry=[],[],[],[],{},[]
    for case,plan in models():
        for phase in ('open','close'):
            for fee,lot in [(FEE,0),(FEE,100),(0.,0)]:
                row,o,c,a,nav=simulate(plan,case,phase,fee,lot)
                results.append(row)
                if fee and not lot:
                    parts.extend(a)
                    if min(plan)==START and case in ('follow','hold','equal_hold','equal_reset'):
                        paths[phase+'_'+case]=nav
                    if case in ('partial','follow'):
                        orders.extend(o)
                        credits.extend(c)
                        assert len(c)==(25 if case=='partial' else 21)
                    if case=='follow':
                        for d in (YEAR,"2026-06-12",HALF):
                            before=nav[DAYS.index(d)-DAYS.index(START)-1]
                            carry.append([phase,d,before,nav[-1],100*(nav[-1]/before-1)])
                        balance=CAP
                        pos=dict.fromkeys(CODES,0.)
                        for d,v in zip(DAYS[DAYS.index(START):],nav):
                            balance+=sum(x[-1] for x in c if x[4]==d)
                            for ordline in o:
                                if d==ordline[2]:
                                    pos[ordline[3]]+=ordline[6]
                                    balance-=sum(ordline[7:10])
                            assert abs(balance+sum(n*PX[d].get(k+'_close',0) for k,n in pos.items())-v)<.001
    assert len(results)==150 and len(paths)==8
    save('results.csv','start case fill fee lot sessions orders dividends commission stamp value return_pct mdd_pct peak trough',results)
    save('orders.csv','case fill date ticker weight price shares_delta amount commission stamp cash',orders)
    save('credits.csv','case fill ticker record ex pay shares per_share cash',credits)
    save('attribution.csv','start case fill ticker price_pnl dividends gross_pp',parts)
    if args.daily:
        save('daily.csv','date '+' '.join(paths),zip(DAYS[DAYS.index(START):],*paths.values()))
    save('carry.csv','fill first prior_close final return_pct',carry)
    print('Verified',len(results),'simulations,',len(credits),'dividend credits')


if __name__=='__main__':
    main()
