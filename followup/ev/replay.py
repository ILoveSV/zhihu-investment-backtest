"""Two independent Snowball stock histories, prior disclosed targets only."""
import csv,io,sys
from pathlib import Path
from collections import defaultdict

HERE=Path(__file__).resolve().parent
A,Y,B,C='sz300033 sh600588 sz002594 sz300750'.split()
START='2020-10-13'
SWITCH='2021-05-19'
CAT='2020-04-21'
END='2026-12-25'
src=(HERE.parents[1]/'dot记录/老倌慢谈_雪球新能源与关停组合调仓.md').read_text()
assert all(k in src for k in ('ZH2313074','ZH2175659','SZ002594 0→100','0→100% @132.21','SZ300033 0→50','SH600588 0→50'))


def read(p):
    with (HERE/p).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))


def save(p,header,data):
    buf=io.StringIO()
    w=csv.writer(buf,lineterminator='\n')
    w.writerow(header.split())
    for r in data:
        assert len(r)==len(header.split())
        w.writerow([round(x,9) if isinstance(x,float) else x for x in r])
    if '--check' in sys.argv:assert (HERE/p).read_bytes()==buf.getvalue().encode()
    else:(HERE/p).write_bytes(buf.getvalue().encode())


q={r['date']:r for r in read('../first/prices.csv')}
days=list(q)
assert list(d for d in days if d>='2020-10-12')==[r['date'] for r in read('prices.csv')]
for r in read('prices.csv'):q[r['date']].update(r)
for sig,d in [('2020-04-20',CAT),('2020-10-12',START),('2021-05-18',SWITCH)]:
    assert days[days.index(sig)+1]==d
events=defaultdict(list)
for r in read('events.csv')+[e for e in read('../first/events.csv') if e['ticker']==C]:
    ex=r['ex']
    assert days[days.index(ex)-1]==r['record']
    n=sum(float(r.get(k,0)) for k in ('new_per_ten','stock_per_ten','transfer_per_ten'))
    events[ex].append((r['ticker'],float(r['cash_per_ten'])/10,1+n/10))
assert sum(map(len,events.values()))==27
assert events['2025-07-29'][0][2]==3 and events['2026-04-10'][0][2]==1.4 and events['2023-04-26'][0][2]==1.8
orders,actions,parts=[],[],[]


def run(start,mode,phase,bp):
    key=[start,mode,phase,bp]
    w={'old':{A:.5,Y:.5},'byd':{B:1.},'catl':{C:1.},'mix':{B:.5,C:.5},'follow':{A:.5,Y:.5}}
    plan={start:w[mode]}
    if mode=='follow':plan[SWITCH]=w['byd']
    cash=peak=1.
    high=start
    low=['','']
    mdd=comm=stamp=0.
    paid=defaultdict(float)
    cost=defaultdict(float)
    pos={}
    nav_before=None
    for i in range(days.index(start),len(days)):
        day=days[i]
        for c,per,mult in events.get(day,[]):
            if c not in pos:continue
            amount=pos[c]*per
            paid[c]+=amount
            cash+=amount
            if bp==5:actions.append([*key,day,c,pos[c],per,amount,mult,pos[c]*mult])
            pos[c]*=mult
        if day in plan:
            prices={c:float(q[day][c+'_'+phase]) for c in sorted(set(pos)|set(plan[day]))}
            assert all(abs(px/float(q[days[i-1]][c+'_close'])-1)<.0999 for c,px in prices.items())
            if pos:
                assert day==SWITCH and set(pos).isdisjoint(plan[day])
                nav_before=cash+sum(prices[c]*pos[c] for c in pos)
            for c,n in pos.items():
                sell=prices[c]*n
                cost[c]-=sell
                comm+=sell*bp/10000
                stamp+=sell*.001
                cash+=sell*(1-bp/10000-.001)
                if bp==5:orders.append([*key,day,c,prices[c],-n,-sell,sell*bp/10000,sell*.001])
            budget=cash/(1+bp/10000)
            pos={}
            for c,fraction in plan[day].items():
                v=budget*fraction
                pos[c]=v/prices[c]
                cost[c]+=v
                comm+=v*bp/10000
                if bp==5:orders.append([*key,day,c,prices[c],pos[c],v,v*bp/10000,0.])
            cash-=budget*(1+bp/10000)
            assert abs(cash)<1e-10
            cash=0.
        nav=cash+sum(n*float(q[day][c+'_close']) for c,n in pos.items())
        if nav>peak:peak,high=nav,day
        if 1-nav/peak>mdd:mdd=1-nav/peak;low=[high,day]
    price=0.
    for c in cost:
        gain=pos.get(c,0.)*float(q[END][c+'_close'])-cost[c]
        price+=gain
        if bp==5:parts.append([*key,c,100*gain,100*paid[c]])
    assert abs(nav-1-price-sum(paid.values())+comm+stamp)<1e-10
    return [*key,len(days)-days.index(start),(nav-1)*100,mdd*100,*low,price*100,sum(paid.values())*100,
            comm*100,stamp*100,'' if nav_before is None else (nav_before-1)*100]


def main():
    cases=[(CAT,['catl']),(START,['follow','old','byd','catl','mix']),
           (SWITCH,['byd','catl','mix','old']),('2025-12-26',['byd','catl','mix','old']),
           ('2026-06-12',['byd','catl','mix','old'])]
    results=[run(start,m,p,bp) for start,models in cases for m in models for p in ('open','close') for bp in (0,5,10)]
    for phase in ('open','close'):
        for fee in (0,5,10):
            by_key={(r[0],r[1]):r[5] for r in results if r[2]==phase and r[3]==fee}
            for start in (START,SWITCH,'2025-12-26','2026-06-12'):
                assert abs(by_key[start,'mix']-(by_key[start,'byd']+by_key[start,'catl'])/2)<1e-9
    assert len([x for x in actions if x[1]=='follow' and x[2]=='open'])==8
    assert len([x for x in actions if x[0]==CAT and x[2]=='open'])==10
    header='start mode phase fee_bp '
    save('results.csv',header+'days return_pct mdd_pct peak trough price_pp dividends_pp commissions_pp stamp_pp pre_switch_return_pct',results)
    save('orders.csv',header+'date code px shares notional commission stamp',orders)
    save('actions.csv',header+'date code old_shares cash_per_share income multiplier new_shares',actions)
    save('parts.csv',header+'code price_pp dividends_pp',parts)
    print('PASS',len(results),'cases')


if __name__=='__main__':main()
