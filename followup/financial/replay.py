"""ZH2043796. Raw A-share prices, fully funded orders, separate rights scenarios."""
import argparse
import csv
import re
from bisect import bisect_right
from collections import defaultdict
from math import ceil, floor
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
P,C,B,E = CODES = ('sh601318','sh600030','sh600036','sz300059')
YEAR,HALF,EXACT,END = '2025-12-26','2026-06-12','2026-06-26','2026-12-25'
CAP,FEE = 1_000_000.,.0005
RECORD,RAISE,PAY,RESUME,LIST = '2022-01-18','2022-01-19','2022-01-20','2022-01-27','2022-02-15'
PRICE,RATE = 14.43,.15
CARDS = [('2019-11-01',{P:1.}),('2020-05-21',{P:.3,C:.3,B:.4}),
         ('2020-10-09',{P:.14,C:.20,B:.15,E:.51}),('2021-06-25',{P:0.,E:.6912})]


def read(name):
    with (HERE/name).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def save(name,header,rows):
    with (HERE/name).open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(header.split())
        for row in rows:
            assert len(row)==len(header.split()), (name,row)
            w.writerow([round(v,6 if name.startswith('rolling') else 9) if isinstance(v,float) else v for v in row])


def inputs():
    src=HERE.parents[1]/'dot记录/老倌慢谈_雪球金融与医药调仓.md'
    text=src.read_text(encoding='utf-8').split('## 医药')[0]
    lines=[s for s in text.splitlines() if s.startswith('| 20') and '取消' not in s]
    assert len(lines)==4 and text.count('**取消**')==1
    for line,(d,weights) in zip(lines,CARDS):
        parsed={k.lower():float(x)/100 for k,x in re.findall(r'((?:SH|SZ)\d+) [0-9.]+→([0-9.]+)%',line)}
        assert line.startswith('| '+d) and parsed.keys()==weights.keys()
        assert all(abs(parsed[k]-v)<1e-9 for k,v in weights.items())
    seen=set()
    for line in text.splitlines():
        if not line.startswith('- 20'):
            continue
        for date,code in re.findall(r'(\d\d-\d\d) [0-9:]+ ((?:SH|SZ)\d+)',line):
            seen.add((code.lower(),line[2:6]+'-'+date))
    assert len(seen)==27
    a,b=read('prices.csv'),read('market.csv')
    days=[r['date'] for r in a]
    assert days==[r['date'] for r in b]==sorted(set(days))
    assert len(days)==1736 and days[-1]==END
    px={r['date']:{k:float(v) for k,v in {**r,**s}.items() if k!='date' and v}
        for r,s in zip(a,b)}
    missing=[]
    for day,r in px.items():
        for k in CODES:
            for side in ['open','close']:
                if k+'_'+side not in r:
                    assert k==C and RECORD<day<RESUME
                    missing.append(day)
                else:
                    assert r[k+'_'+side]>0
    assert len(missing)==12 and len(set(missing))==6
    for d in set(missing):
        px[d][C+'_close']=px[RECORD][C+'_close']
    actions=defaultdict(list)
    payouts=read('dividends.csv')
    assert len(payouts)==len({(x['code'],x['ex']) for x in payouts})==38
    for row in payouts:
        record,ex,pay=row['record'],row['ex'],row['pay']
        assert days[days.index(ex)-1]==record and pay==ex
        actions[record].append((row['code'],ex,float(row['per_share']),float(row['bonus'])))
    dates=[days[bisect_right(days,d)] for d,_ in CARDS]
    assert dates==['2019-11-04','2020-05-22','2020-10-12','2021-06-28']
    return px,days,actions,dates,seen


PX,DAYS,ACTIONS,FILLS,SEEN=inputs()
START,LAST=FILLS[0],FILLS[-1]
FOLLOW=dict(zip(FILLS,[w for _,w in CARDS]))


def simulate(model,plan,side,rights='cash',fee=FEE,lot=0):
    cash=peak=CAP
    start=min(plan)
    head=[model,side]
    units=dict.fromkeys(CODES,0.)
    flows=dict.fromkeys(CODES,0.)
    distributions=dict.fromkeys(CODES,0.)
    orders,events,subscription,alloc,nav,entries=[],[],[],[],{},{}
    old=allowed=paid=0
    first=top=bottom=start
    dd=0.
    pending=defaultdict(list)
    def trade(k,n,kind='trade'):
        nonlocal cash
        if abs(n)<1e-8:
            return
        if kind=='rights':
            assert k==C and day==PAY
            price,commission,duty=PRICE,0.,0.
        else:
            assert not (k==C and RECORD<day<LIST)
            price=q[k+'_'+side]
            assert 0<price and abs(price/PX[DAYS[i-1]][k+'_close']-1)<.099
            commission,duty=abs(n)*price*fee,max(-n,0)*price*stamp
            units[k]+=n
            assert units[k]>=-1e-7
        flows[k]+=n*price
        cash-=n*price+commission+duty
        assert cash>=-1e-6, (day,k,cash)
        orders.append(head+[day,k,kind,price,n,n*price,commission,duty,max(cash,0.)])
    for i in range(DAYS.index(start),len(DAYS)):
        day=DAYS[i]
        q=PX[day]
        stamp=.001 if day<'2023-08-28' else .0005
        for k,rec,n,dist,ratio in pending[day]:
            # Each pay date equals the ex date for the frozen sample.
            units[k]+=n*ratio
            cash+=n*dist
            distributions[k]+=n*dist
            events.append(head+[k,rec,day,n,dist,n*dist,n*ratio])
        if day in plan:
            weights=plan[day].copy()
            assert sum(weights.values())<=1.000000001
            values={k:units[k]*q[k+'_'+side] for k in CODES}
            locked=sum(v for k,v in values.items() if k not in weights)
            total=cash+sum(values.values())
            post=total
            for _ in range(18):
                # Only named legs are tradable. A deficit reduces the target, never the locked shares.
                cap=min(post,(post-locked)/sum(weights.values()))
                delta={k:w*cap-values[k] for k,w in weights.items()}
                post=total-sum(abs(v)*fee+max(-v,0)*stamp for v in delta.values())
            for k in sorted(weights,key=lambda k:delta[k]):
                target=weights[k]*cap/q[k+'_'+side]
                if lot:
                    target=units[k]+floor((target-units[k])/lot)*lot
                    assert target>=-1e-8 and abs((target-units[k])/lot-round((target-units[k])/lot))<1e-8
                trade(k,target-units[k])
            new=[units[k]*q[k+'_'+side] for k in CODES]
            wealth=sum(new)+cash
            alloc.append(head+[day,wealth]+[100*v/wealth for v in new+[cash]]+
                         [max(0.,weights.get(E,0)*wealth-new[-1]) if weights.get(E)!=1 else ''])
        if day==RECORD and units[C]:
            old=units[C]
            allowed=floor(old*RATE+1e-9)
            before=cash
        if day==RAISE and allowed and rights=='funded':
            # Alternative: an additional sale, independent of any platform card.
            unit=q[E+'_'+side]*(1-stamp-fee)
            needed=allowed*PRICE-cash
            if needed>0:
                trade(E,-ceil(needed/unit/100)*100,'fund')
        if day==PAY and allowed:
            paid=0 if rights=='skip' else min(allowed,floor(cash/PRICE))
            if rights=='funded':
                assert paid==allowed
            trade(C,paid,'rights')
            subscription.append(head+[old,allowed,before,allowed*PRICE,paid,paid*PRICE,cash])
        if day==LIST:
            units[C]+=paid
        for k,ex,dist,ratio in ACTIONS[day]:
            if units[k]:
                pending[ex].append((k,day,units[k],dist,ratio))
        frozen=paid*(PRICE if day<RESUME else q[C+'_close']) if PAY<=day<LIST else 0.
        position={k:units[k]*q[k+'_close'] for k in CODES}
        wealth=cash+sum(position.values())+frozen
        nav[day]=wealth
        if i+1<len(DAYS) and DAYS[i+1] in (YEAR,HALF,EXACT) and day>=LIST:
            entries[DAYS[i+1]]={k:v/wealth for k,v in position.items() if v}
        if wealth>peak:
            peak,first=wealth,day
        if 1-wealth/peak>dd:
            top,bottom,dd=first,day,1-wealth/peak
    fees,duties=[sum(r[j] for r in orders) for j in (8,9)]
    parts=[]
    for k in CODES:
        price_pnl=position[k]-flows[k]
        if price_pnl or distributions[k]:
            parts.append([start]+head+[k,price_pnl,distributions[k],100*(price_pnl+distributions[k])/CAP])
    assert abs(wealth-CAP-sum(r[4]+r[5] for r in parts)+fees+duties)<1e-5
    result=[start]+head+[rights,fee,lot,len(nav),len(orders),fees,duties,sum(distributions.values()),
                         cash,wealth,100*(wealth/CAP-1),100*dd,top,bottom]
    if model=='follow':
        assert len(events)==26 and {(x[2],x[4]) for x in events}|{(C,RESUME)}==SEEN
        buys=[r[6] for r in orders if r[3]==E]
        assert len(buys)==2 and abs(units[E]-(buys[0]*1.728+buys[1]*1.44))<1e-6
        assert abs(old+paid-units[C])<1e-6
        assert len([r for r in orders if r[2]==LAST])==2
    return result,orders,events,subscription,alloc,nav,entries,parts


def check_path(orders,events,nav):
    cash=CAP
    units=dict.fromkeys(CODES,0.)
    wait=0.
    for d,v in nav.items():
        for r in orders:
            if r[2]==d:
                cash-=sum(r[7:10])
                if r[4]=='rights':
                    wait+=r[6]
                else:
                    units[r[3]]+=r[6]
        if d==LIST:
            units[C]+=wait
            wait=0.
        for r in events:
            if r[4]==d:
                cash+=r[7]
                units[r[2]]+=r[8]
        valuation=sum(n*PX[d][k+'_close'] for k,n in units.items())
        valuation+=wait*(PRICE if d<RESUME else PX[d][C+'_close'])
        assert cash>=-1e-6 and abs(cash+valuation-v)<1e-6


def inspect_path(summary,orders,events,nav,days,px,actions,codes,save,listed,cap,fee):
    _,c,b,e=codes
    symbols=(c,b,e)
    trades=[r for r in orders if r[:2]==['follow','open']]
    credits=[r for r in events if r[:2]==['follow','open']]
    selected=next(x for x in summary if x[1:3]==['follow','open'])
    peak,trough=selected[-2:]
    assert peak<'2022-01-18'<listed<trough

    def shares(k,day):
        return sum(x[6] for x in trades if x[3]==k and x[2]<=day)+sum(
            x[8] for x in credits if x[2]==k and x[4]<=day)

    def value(k,day):
        return shares(k,day)*px[day][k+'_close']

    draw=[]
    for k in symbols:
        dividends=sum(x[7] for x in credits if x[2]==k and peak<x[4]<=trough)
        cost=sum(sum(x[7:10]) for x in trades if x[3]==k and peak<x[2]<=trough)
        change=value(k,trough)-value(k,peak)+dividends-cost
        draw.append([k,peak,trough,value(k,peak),value(k,trough),dividends,cost,change,100*change/nav[peak]])
    assert abs(sum(x[-1] for x in draw)+selected[14])<1e-6
    save('drawdown.csv','code peak trough initial_stock final_stock dividends purchase_cost pnl drawdown_pp',draw)

    # Buy on every qualifying open after the placement is tradable. A new holder
    # buying on an ex date does not receive the dividend for the previous record.
    checks={(x[0],x[6],x[1]):x[13] for x in summary if x[2]=='open' and x[4]==fee and not x[5]}
    for n in [134,242]:
        rows=[]
        omitted=[]
        for i in range(days.index(listed)+1,len(days)-n+1):
            start,prev,end=days[i],days[i-1],days[i+n-1]
            if any(px[start][k+'_open']/px[prev][k+'_close']>=(1.199 if k==e else 1.099)
                   for k in symbols):
                omitted.append(start)
                continue
            w={k:value(k,prev)/nav[prev] for k in symbols}
            cash=1-sum(w.values())
            assert cash>=0
            h=dict.fromkeys(symbols,1.)
            income=dict.fromkeys(symbols,0.)
            for date,items in sorted(actions.items()):
                if start<=date<end:
                    for k,ex,rate,bonus in items:
                        if k in h:
                            assert ex<=end
                            income[k]+=h[k]*rate
                            h[k]*=1+bonus
            returns={k:(h[k]*px[end][k+'_close']+income[k])/px[start][k+'_open']-1 for k in symbols}
            def total(weights):
                cost=fee*sum(weights.values())
                return 100*(sum(weights[k]*returns[k] for k in symbols)-cost)/(1+cost)
            copy=total(w)
            equal=total({k:1/3 for k in symbols})
            matched=total({k:(1-cash)/3 for k in symbols})
            for name,x in [('copy',copy),('equal',equal),('matched',matched)]:
                if (start,n,name) in checks:
                    assert abs(x-checks[start,n,name])<1e-7
            rows.append([start,end,copy,equal,matched,copy-equal,copy-matched])
        assert omitted==['2023-08-28','2024-09-30','2024-10-08']
        save('rolling'+str(n)+'.csv','start end copy_pct equal_pct matched_pct minus_equal_pp minus_matched_pp',rows)
        print(n,'days',len(rows),'positive',sum(r[2]>0 for r in rows))
        for col in (-2,-1):
            print('wins',sum(r[col]>0 for r in rows),'median difference',median(r[col] for r in rows))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--daily',action='store_true')
    args=parser.parse_args()
    summary,orders,events,rights,allocation,paths,carry,parts=[],[],[],[],[],{},[],[]
    models={'follow':FOLLOW,'skip':FOLLOW,'sweep_funded':{**FOLLOW,LAST:{P:0.,E:1.}},'hold':{START:{P:1.}},
            'stop_may':dict(list(FOLLOW.items())[:2]),'stop_oct':dict(list(FOLLOW.items())[:3]),
            'sweep':{**FOLLOW,LAST:{P:0.,E:1.}}}
    for side in ('open','close'):
        for fee,lot in [(FEE,0),(FEE,100),(0.,0)]:
            for name,plan in models.items():
                mode={'skip':'skip','sweep_funded':'funded'}.get(name,'cash')
                result,o,e,r,a,nav,entries,contrib=simulate(name,plan,side,mode,fee,lot)
                summary.append(result)
                if name=='follow':
                    base=entries
                if fee and not lot:
                    check_path(o,e,nav)
                    orders+=o
                    events+=e
                    rights+=r
                    allocation+=a
                    parts+=contrib
                    paths[name+'_'+side]=nav
                    for day,weights in entries.items():
                        prev=nav[DAYS[DAYS.index(day)-1]]
                        carry.append([name,side,day,prev,nav[END],100*(nav[END]/prev-1)]+
                                     [weights.get(k,0)*100 for k in CODES]+[100*(1-sum(weights.values()))])
            for day,weights in base.items():
                assumptions={'copy':weights,'stocks':{k:v/sum(weights.values()) for k,v in weights.items()},
                             'equal':{k:1/3 for k in (C,B,E)},
                             'matched':{k:sum(weights.values())/3 for k in (C,B,E)},'residual_c':{E:.6912,C:.3088},
                             'residual_b':{E:.6912,B:.3088},'residual_cash':{E:.6912},
                             'east':{E:1.},'citic':{C:1.},'cmb':{B:1.},'pingan':{P:1.}}
                for key,mix in assumptions.items():
                    result,o,e,r,a,nav,_,contrib=simulate(key,{day:mix},side,'cash',fee,lot)
                    summary.append(result)
                    if fee and not lot:
                        check_path(o,e,nav)
                        parts+=contrib
    assert len(summary)==240
    assert abs(paths['follow_open'][END]-paths['skip_open'][END]-
               rights[0][6]*(PX[END][C+'_close']-PRICE+sum(float(x['per_share']) for x in read('dividends.csv')
                             if x['code']==C and x['record']>=LIST)))<1e-6
    save('results.csv','start model fill rights fee lot sessions orders commission stamp dividends cash value return_pct mdd_pct peak trough',summary)
    save('orders.csv','model fill date code kind price shares_delta gross commission stamp cash',orders)
    save('credits.csv','model fill code record ex shares per_share cash bonus_shares',events)
    save('rights.csv','model fill record_shares maximum available full_cost subscribed cost remaining',rights)
    save('weights.csv','model fill date assets pingan_pct citic_pct cmb_pct east_pct cash_pct east_shortfall_yuan',allocation)
    save('attribution.csv','start model fill code price_pnl dividends gross_pp',parts)
    save('carry.csv','model fill first previous_close final return_pct pingan_pct citic_pct cmb_pct east_pct cash_pct',carry)
    inspect_path(summary,orders,events,paths['follow_open'],DAYS,PX,ACTIONS,CODES,save,LIST,CAP,FEE)
    if args.daily:
        save('daily.csv','date '+' '.join(paths),([d]+[nav[d] for nav in paths.values()] for d in DAYS[1:]))
    print('Verified',len(summary),'cases,',len(paths),'long-term paths,',len(events),'credits')


if __name__=='__main__':
    main()
