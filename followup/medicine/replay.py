"""Single-entry medicine allocations. Cash dividends retained, gross of investor-specific tax."""
import csv
from math import floor
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODES = ['sz002821','sh603259','sz300347']
WEIGHTS = {'card':(25,75,0),'old':(41.36,39.49,19.16),'drop_tigermed':(41.36,58.65,0),
           'equal_two':(50,50,0),'equal_three':(1,1,1),
           'asymchem':(1,0,0),'wuxi':(0,1,0),'tigermed':(0,0,1)}
WINDOWS = {'full':'2025-05-09','year':'2025-12-26','half':'2026-06-12'}
VARIANTS = {'base':(.0005,0),'free':(0,0),'double':(.001,0),'hundred':(.0005,100)}


def read(file):
    with (HERE/file).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def write(file,header,rows):
    with (HERE/file).open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(header.split())
        for row in rows:
            w.writerow([round(x,8) if isinstance(x,float) else x for x in row])


quotes={r['date']:r for r in read('prices.csv')}
days=list(quotes)
assert len(days)==401 and days==sorted(days) and days[0]=='2025-05-08' and days[-1]=='2026-12-25'
divs={(r['ticker'],r['ex']):float(r['cash']) for r in read('dividends.csv')}
assert len(divs)==8 and abs(divs['sh603259','2025-05-21']-(.98169+.35))<1e-12
for r in read('dividends.csv'):
    assert r['record']==days[days.index(r['ex'])-1] and r['ex']==r['pay']
for d in WINDOWS.values():
    prior=quotes[days[days.index(d)-1]]
    for k in CODES:
        for phase in ['open','close']:
            assert abs(float(quotes[d][k+'_'+phase])/float(prior[k+'_close'])-1)<.099


def run(start,phase,name,variant):
    fee,lot=VARIANTS[variant]
    w=WEIGHTS[name]
    initial=100000.
    money=peak=initial
    high_day='principal'
    worst=income=cost=0.
    peak_day=trough=''
    shares={}; price={}
    for k,weight in zip(CODES,w):
        price[k]=float(quotes[start][k+'_'+phase])
        q=initial*(weight/sum(w))/(price[k]*(1+fee))
        shares[k]=floor(q/lot)*lot if lot else q
        gross=shares[k]*price[k]
        cost+=gross*fee
        money-=gross*(1+fee)
    assert money>=-1e-8
    idle=money
    path={}
    for d in days[days.index(start):]:
        if d>start:
            flow=sum(q*divs.get((k,d),0) for k,q in shares.items())
            income+=flow
            money+=flow
        value=money+sum(q*float(quotes[d][k+'_close']) for k,q in shares.items())
        path[d]=value
        if value>=peak:
            high_day,peak=d,value
        if 1-value/peak>worst:
            worst,peak_day,trough=1-value/peak,high_day,d
    # Rebuild final wealth independently from entry-to-end prices and eligible distributions.
    pnl=sum(q*(float(quotes[days[-1]][k+'_close'])-price[k]) for k,q in shares.items())
    cash=sum(shares[k]*amount for (k,d),amount in divs.items() if d>start)
    assert abs(cash-income)<1e-6 and abs(initial+pnl+cash-cost-value)<1e-6
    return [(value/initial-1)*100,worst*100,peak_day,trough,income,cost,idle,
            *[shares[k] for k in CODES]], path


def main():
    results=[]; inherited=[]; effects=[]
    for window,d in WINDOWS.items():
        for phase in ['open','close']:
            for v in VARIANTS:
                ret={}
                for name in WEIGHTS:
                    metrics,path=run(d,phase,name,v)
                    results.append([window,d,len(path),phase,v,name,*metrics])
                    ret[name]=metrics[0]
                    if v=='base' and window=='full':
                        for label,first in list(WINDOWS.items())[1:]:
                            base=path[days[days.index(first)-1]]
                            inherited.append([label,first,phase,name,100*(path[days[-1]]/base-1)])
                delta=ret['card']-ret['old']
                a=ret['drop_tigermed']-ret['old']
                b=ret['card']-ret['drop_tigermed']
                assert abs(delta-a-b)<1e-9
                if v!='hundred':
                    for name,w in WEIGHTS.items():
                        proxy=sum(x*ret[k] for x,k in zip(w,['asymchem','wuxi','tigermed']))/sum(w)
                        assert abs(ret[name]-proxy)<1e-9
                effects.append([window,phase,v,delta,a,b,ret['card']-ret['equal_two']])
    write('results.csv','window entry days phase variant model return_pct mdd_pct peak trough dividends_yuan fee_yuan idle_yuan sz002821 sh603259 sz300347',results)
    write('effects.csv','window phase variant card_minus_old_pp sell_tigermed_pp trim_asymchem_pp card_minus_equal_two_pp',effects)
    write('inherited.csv','window first original_phase model carried_return_pct',inherited)
    print('PASS',len(results),'new cash scenarios,',len(inherited),'carried comparisons')


if __name__=='__main__':
    main()
