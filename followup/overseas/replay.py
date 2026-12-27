"""Post-publication equity-sleeve proxy. Use exchange prices. NAV is only a retrospective attribution."""
import csv
from pathlib import Path
from math import floor

HERE=Path(__file__).resolve().parent
A,U,N,H,C='sh510300 sh513500 sh513100 sz159920 sh513050'.split()
ALLOCS={'proxy':{U:60,A:30,H:5,C:5},'domestic_tilt':{U:30,A:60,H:5,C:5},
        'a_only':{A:100},'sp_only':{U:100},'hk_only_tail':{U:60,A:30,H:10},
        'cn_only_tail':{U:60,A:30,C:10},'nasdaq':{N:60,A:30,H:5,C:5},
        'no_tail':{U:60,A:40}}
DIV={'2025-06-18':.088,'2026-01-19':.123}
STARTS=['2024-11-28','2025-12-26','2026-06-12']


def read(name):
    with (HERE/name).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def save(name,fields,rows):
    with (HERE/name).open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(fields.split())
        for r in rows:
            assert len(r)==len(fields.split())
            w.writerow([round(x,9) if isinstance(x,float) else x for x in r])


base={r['date']:r for r in read('prices.csv')}
core={r['date']:r for r in read('../core/prices.csv')}
days=list(base)
assert len(days)==506 and days[1]==STARTS[0]
q={d:{**base[d],**core[d]} for d in days}
halt={(r['ticker'],r['date'],r['phase']) for r in read('../core/evidence/halts.csv')}
nav={r['date']:float(r['bosera']) for r in read('nav/net_values.csv') if r['bosera']}
assert max(nav)=='2026-12-24' and days[-1]=='2026-12-25'
assert all(nav[d]>0 for d in days[1:-1])
assert len([d for d in days if d>='2025-12-26'])==242


def calc(d,name,phase,variant):
    w=ALLOCS[name]
    assert sum(w.values())==100
    fee={'zero':0.,'double':.001}.get(variant,.0005)
    capital=100000. if variant=='lot' else 1.
    px={k:float(q[d][k+'_'+phase]) for k in w}
    prior={k:float(q[days[days.index(d)-1]][k+'_close']) for k in w}
    assert all((k,d,phase) not in halt and abs(px[k]/prior[k]-1)<.099 for k in w)
    shares={k:capital*v/100/(1+fee)/px[k] for k,v in w.items()}
    if variant=='lot':
        lots={k:floor(capital*v/100/(1+fee)/prior[k]/100) for k,v in w.items()}
        need=sum(lots[k]*100*px[k]*(1+fee) for k in w)
        factor=min(1.,capital/need)
        shares={k:100*floor(lots[k]*factor) for k in w}
    traded=sum(n*px[k] for k,n in shares.items())
    cash=capital-traded*(1+fee)
    assert cash>=-1e-8
    peak=capital
    dd=0.
    path={}
    accrued=0.
    for t in days[days.index(d):]:
        if t>d:
            accrued+=DIV.get(t,0.)*shares.get(A,0.)
        total=cash+accrued+sum(n*float(q[t][k+'_close']) for k,n in shares.items())
        path[t]=total
        peak=max(peak,total)
        dd=max(dd,1-total/peak)
    contribution={k:(float(q[days[-1]][k+'_close'])-px[k])*n for k,n in shares.items()}
    result=(total/capital-1)*100
    assert abs((sum(contribution.values())+accrued-fee*traded)/capital*100-result)<1e-7
    rows=[[d,name,phase,k,w[k],px[k],float(q[days[-1]][k+'_close']),v*100/capital,
           (accrued if k==A else 0.)*100/capital] for k,v in contribution.items()]
    return [d,name,phase,variant,len(path),result,dd*100,fee*traded/capital*100,accrued/capital*100,cash/capital*100],rows,path


def main():
    rows,parts,paths,valuation=[],[],{},[]
    for d in STARTS:
        for name in ALLOCS:
            for phase in ('open','close'):
                for variant in ('base','lot','zero','double'):
                    r,a,path=calc(d,name,phase,variant)
                    rows.append(r)
                    if variant=='base':
                        parts.extend(a)
                        if d==STARTS[0] and phase=='close':
                            paths[name]=path
                        if phase=='close' and U in ALLOCS[name]:
                            end=max(nav)
                            market=(path[end]-1)*100
                            end_price=float(q[end][U+'_close'])
                            start_price=float(q[d][U+'_close'])
                            diff=(end_price/start_price-nav[end]/nav[d])*ALLOCS[name][U]/1.0005
                            valuation.append([d,end,name,market,market-diff,diff])
    save('results.csv','first proxy fill mode days return_pct mdd_pct fee_pct div_pct cash_pct',rows)
    save('attribution.csv','first proxy fill ticker target_pct buy_price last_close price_pp div_pp',parts)
    save('daily.csv','date '+' '.join(paths),([d,*[v[d] for v in paths.values()]] for d in days[1:]))
    save('valuation.csv','start end model market_pct nav_substitution_pct difference_pp',valuation)
    print('PASS',len(rows),'strategies,',len(valuation),'valuation checks')


if __name__=='__main__':
    main()
