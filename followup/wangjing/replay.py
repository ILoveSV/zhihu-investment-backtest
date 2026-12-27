"""One public rotation, no daily rebalancing. Standard library only."""
from pathlib import Path
from decimal import Decimal as D
import csv,sys,io
from bisect import bisect_right

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
CODES=['sh513820','sz159227','sh512980']
OLD,AIR,MEDIA=CODES
END='2026-12-25'
POSTED='2026-07-18'
STATED='2026-07-15'


def rows(path):
    with (HERE/path).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def save(name,columns,data):
    buf=io.StringIO()
    out=csv.writer(buf,lineterminator='\n')
    out.writerow(columns.split())
    out.writerows([round(x,8) if isinstance(x,D) else x for x in row] for row in data)
    if '--check' in sys.argv:
        assert (HERE/name).read_bytes()==buf.getvalue().encode(),name
    else:
        (HERE/name).write_bytes(buf.getvalue().encode())


bars={r['day']:r for r in rows('prices.csv')}
days=list(bars)
assert days==[r['date'] for r in rows(ROOT/'baseline/quotes/sse_price_index.csv')
              if '2026-06-12'<=r['date']<=END]
assert len(days)==134
first=days[bisect_right(days,POSTED)]
assert first=='2026-07-20'
dividends=rows('dividends.csv')
assert sum(D(r['per_share']) for r in dividends if r['ex']<=END)==D('.020')
assert all(r['code']==OLD and r['registration']<r['ex']<=r['pay'] for r in dividends)
halts={(r['date'],r['phase']) for p in ('audit/halts.csv','baseline/additional_halts.csv')
       for r in rows(ROOT/p) if r['ticker'] in CODES}


def quote(day,code,phase):
    q=D(bars[day][code+'_'+phase])
    assert 0<D(bars[day][code+'_low'])<=q<=D(bars[day][code+'_high'])
    return q


def snapshot_checks():
    s=rows('snapshots.csv')
    for r in s:
        assert D(r['shares'])*quote(r['day'],r['code'],'close')==D(r['value'])
    pre=[r for r in s if r['day']<=POSTED]
    assert len(pre)==7 and {r['code'] for r in pre}==set(CODES)
    assert len(s)==15
    return len(s)


def outcome(entry,phase,fee_bp,air_pct=50):
    assert (entry,phase) not in halts
    fee=D(fee_bp)/10000
    old,a,m=[quote(entry,c,phase) for c in CODES]
    wa=D(air_pct)/100
    budget=(1-fee)/(1+fee)
    xa,xm=budget*wa/a,budget*(1-wa)/m
    assert abs((xa*a+xm*m)*(1+fee)+fee-1)<D('1E-20')
    peak=[D(1)]*2
    mdd=[D(0)]*2
    for d in days[days.index(entry):]:
        # Dividends receivable are marked from the ex date, never reinvested.
        income=sum(D(r['per_share']) for r in dividends if entry<r['ex']<=d)
        hold=(quote(d,OLD,'close')+income)/old
        switch=xa*quote(d,AIR,'close')+xm*quote(d,MEDIA,'close')
        for i,v in enumerate([hold,switch]):
            peak[i]=max(peak[i],v)
            mdd[i]=max(mdd[i],1-v/peak[i])
    assert abs(switch-budget*(wa*quote(END,AIR,'close')/a+(1-wa)*quote(END,MEDIA,'close')/m))<D('1E-20')
    return [entry,phase,fee_bp,air_pct,len(days)-days.index(entry),old,a,m,
            (hold-1)*100,(switch-1)*100,(switch-hold)*100,
            mdd[0]*100,mdd[1]*100,(switch-hold)*old*234400]


def main():
    n=snapshot_checks()
    records=[]
    for label,entry in [('retrospective',STATED),('public',first),
                         ('plus_one',days[days.index(first)+1]),('plus_five',days[days.index(first)+5])]:
        for phase in ('open','close'):
            for fee in (0,5,10):
                for weight in (0,50,100):
                    records.append([label,*outcome(entry,phase,fee,weight)])
    save('results.csv','case entry phase fee_bp air_pct sessions old_price air_price media_price hold_pct rotation_pct delta_pp hold_mdd_pct rotation_mdd_pct delta_yuan_on_234400',records)
    bounds=[]
    for c,shares,published in zip(CODES,[234400,138900,171500],[270000,135000,135000]):
        lo,hi=[quote(STATED,c,k)*shares for k in ['low','high']]
        bounds.append([c,shares,published,lo,hi,lo<=published<=hi])
    save('bounds.csv','code assumed_shares reported_approx_yuan gross_low gross_high in_band',bounds)
    print('PASS',n,'snapshot quotes,',len(records),'scenarios')


if __name__=='__main__':
    main()
