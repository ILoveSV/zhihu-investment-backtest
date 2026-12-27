"""Cross-check two ambiguous allocation snapshots and replay only after publication."""
import csv
from pathlib import Path
import io,sys
from bisect import bisect_right

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
END='2026-12-25'
CODES=('sh513100','sh513500','sh515450','sh518880','sh511260')
POST1,POST2='2026-08-04','2026-08-31'
W7=(.1995,.1369,.2731,.2722,.1183)
W8=(.1565,.1081,.3656,.1069,.2629)
TARGET=(.30,.15,.25,.20,.10)
GAPS=(-.1435,-.0419,.1156,.0069,.0629)
ALT=tuple(round(a+b,4) for a,b in zip(TARGET,GAPS))
WEIGHTS={'july':W7,'august':W8,'from_gap':ALT,'target':TARGET}
source=(ROOT/'dot记录/马风0213_两期哑铃资配与规则核对.md').read_text(encoding='utf8')
for i,kind in enumerate(['纳指ETF','标普ETF','红利低波ETF','黄金ETF','国债ETF']):
    row,=[s for s in source.splitlines() if s.startswith('| '+kind+' |')]
    data=[float(x.strip().rstrip('%'))/100 for x in row.split('|')[2:6]]
    assert all(abs(x-y)<1e-10 for x,y in zip(data,[W7[i],W8[i],TARGET[i],GAPS[i]]))
assert all(abs(sum(w)-1)<1e-10 for w in WEIGHTS.values())


def rows(path):
    with (ROOT/path).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def save(name,columns,records):
    buf=io.StringIO()
    s=csv.writer(buf,lineterminator='\n')
    s.writerow(columns.split())
    for r in records:s.writerow([round(x,8) if isinstance(x,float) else x for x in r])
    if '--check' in sys.argv:
        assert (HERE/name).read_bytes()==buf.getvalue().encode(),name
    else:
        (HERE/name).write_bytes(buf.getvalue().encode())


cal=[r['date'] for r in rows('baseline/quotes/sse_price_index.csv') if '2026-07-01'<=r['date']<=END]
FIRST,SECOND=[cal[bisect_right(cal,s)] for s in (POST1,POST2)]
assert (FIRST,SECOND)==('2026-08-05','2026-09-01')
prices={}
for book,codes in [('core',CODES[:2]),('baskets',CODES[2:]+('sh511090',))]:
    data=[r for r in rows('followup/'+book+'/prices.csv') if r['date'] in cal]
    assert [r['date'] for r in data]==cal
    for code in codes:
        prices[code]={r['date']:{k:float(r[code+'_'+k]) for k in ('open','close')} for r in data}
        f=ROOT/'baseline/quotes'/(code+'.csv')
        if f.exists():
            old={r['date']:{k:float(r[k]) for k in ('open','close')} for r in rows(f) if r['date'] in cal}
            assert old==prices[code]
halts=set()
divs=[]
for book in ('core','baskets'):
    folder='followup/'+book+'/evidence/'
    for r in rows(folder+'halts.csv'):
        halts.add((r['ticker'],r['date'],r['phase']))
    for r in rows(folder+'dividends.csv'):
        if r['ticker'] in prices and FIRST<=r['ex']<=END:
            assert r['pay']<=END
            divs.append((r['ticker'],r['ex'],float(r['cash'])))
assert len(divs)==4
assert all(('sh513100',d,'open') in halts for d in (FIRST,SECOND))


def implied(a,b,w):
    # Normalize initial invested sleeve (ex cash) to one. No corporate actions in this interval
    # affect share counts. Cash distributions are outside the five positions.
    growth=[prices[c][b]['close']/prices[c][a]['close'] for c in CODES]
    untouched=[g*v for g,v in zip(growth,W7)]
    k=[v/t for v,t in zip(untouched,w)]
    # Independent rounding bands relax the sum-to-one condition, making rejection conservative.
    eps=.00005
    lo=[(v-eps)*g/(t+eps) for v,g,t in zip(W7,growth,w)]
    hi=[(v+eps)*g/(t-eps) for v,g,t in zip(W7,growth,w)]
    compatible=max(*lo)<=min(hi[:2])
    k_us=sum(untouched[:2])/sum(w[:2])
    net=[k_us*t-v for t,v in zip(w,untouched)]
    assert abs(sum(net[:2]))<1e-12
    return [a,b,*k,max(k),sum(untouched),max(k)-sum(untouched),k_us,
            *[v*100 for v in net],max(lo),min(hi[:2]),int(compatible)]


def audit():
    summary=[]
    for name in ('august','from_gap'):
        w=WEIGHTS[name]
        grid=[implied(a,b,w) for a in cal if a<=POST1 for b in cal if FIRST<=b<=POST2]
        summary.append([name,len(grid),min(r[7] for r in grid),max(r[7] for r in grid),
                        min(r[-3]-r[-2] for r in grid),sum(r[-1] for r in grid)])
    cols='start end k_nasdaq k_sp500 k_dividend k_gold k_bond min_k unchanged_value min_add_at_end k_us net_nasdaq net_sp500 net_dividend net_gold net_bond buy_floor_round us_ceiling_round possible'
    save('checks.csv','variant '+cols,[[name,*implied(a,b,WEIGHTS[name])]
         for name in ('august','from_gap') for a,b in [('2026-07-31',POST2),(POST1,POST2),(FIRST,SECOND)]])
    # Test the one relaxed hit for the alternate reading with an exact rounded witness.
    rec=implied('2026-07-08','2026-08-05',ALT)
    assert rec[-1] and summary[1][-1]==1 and summary[0][-1]==0
    a,b,k=rec[0],rec[1],rec[10]
    marked=[v*prices[c][b]['close']/prices[c][a]['close'] for c,v in zip(CODES,W7)]
    witness=[marked[0]/k,marked[1]/k,*ALT[2:]]
    assert abs(sum(witness)-1)<1e-10 and all(abs(x-y)<.00005 for x,y in zip(witness,ALT))
    unit=[]
    for code,x,y,n in zip(CODES,witness,marked,[0,0,2,1,1]):
        added=x*k-y
        if not n:
            assert abs(added)<1e-10
            continue
        assert added>0
        px=[prices[code][d]['close'] for d in cal if a<d<=b]
        # Relax both published weights by 0.005 percentage points. Any feasible k
        # lies in the intersection of the lower bound and the US no-trade ceiling.
        j=CODES.index(code)
        eps=.00005
        growth=px[-1]/prices[code][a]['close']
        low=max(0,(ALT[j]-eps)*rec[-3]-(W7[j]+eps)*growth)
        high=(ALT[j]+eps)*rec[-2]-(W7[j]-eps)*growth
        assert low<=added<=high
        unit.append([a,b,code,n,100*added,100*low*min(px)/px[-1]/n,100*high*max(px)/px[-1]/n])
    assert max(r[5] for r in unit)>min(r[6] for r in unit)
    save('unit_test.csv','start end proxy count net_value_pct_initial_sleeve min_cost_per_unit_pct max_cost_per_unit_pct',unit)
    save('date_scan.csv','variant pairs min_buy_k max_buy_k min_incompatibility_round feasible_relaxed',summary)
    capacity=[]
    for name,parts in [('july',[0,0,2,1,0]),('august',[0,0,2,1,1]),('from_gap',[0,0,2,1,1])]:
        limit=min(v/n for v,n in zip(WEIGHTS[name],parts) if n)
        capacity.append([name,100*limit,30*limit])
    save('unit_limits.csv','variant max_unit_pct_sleeve max_unit_pct_account_30',capacity)


def replay(plan,phase,allocation,bond,fee_bp,ledger):
    codes=CODES[:4]+(bond,)
    signals={FIRST:W7}
    if plan=='target':signals={FIRST:TARGET}
    if plan.startswith('buy_'):
        assert allocation==.3
        signals[SECOND]=(0,0,2,1,1)
    if plan in ('august','from_gap'):signals[SECOND]=WEIGHTS[plan]
    if plan=='target_reset':signals={FIRST:TARGET,SECOND:TARGET}
    if plan.startswith('fresh_'):signals={SECOND:WEIGHTS[plan[6:]]}
    cash,peak,mdd,fees,dividend=1.,1.,0.,0.,0.
    shares=[0.]*5
    fills,blocked=[],[]
    dates=[d for d in cal if d>=min(signals)]
    for d in dates:
        for c,ex,amt in divs:
            if ex==d and c in codes:
                # No orders after 1 September. Subsequent receivables never finance purchases.
                assert d>max(signals)
                income=shares[codes.index(c)]*amt
                cash+=income
                dividend+=income
        if d in signals:
            assert d>POST1 and (d!=SECOND or d>POST2)
            prior=cal[cal.index(d)-1]
            marks=[]
            for i,c in enumerate(codes):
                stopped=(c,d,phase) in halts
                if stopped and signals[d][i]:blocked.append((d,c))
                marks.append(prices[c][prior]['close'] if stopped else prices[c][d][phase])
            old=[n*p for n,p in zip(shares,marks)]
            pre=cash+sum(old)
            target=pre*allocation
            rate=fee_bp/10000
            for _ in range(15):
                trades=[0 if (c,d,phase) in halts else target*w-v for c,w,v in zip(codes,signals[d],old)]
                cost=sum(abs(v)*rate for v in trades)
                target=(pre-cost)*allocation
            if d==SECOND and plan.startswith('buy_'):
                # One assumed unit, expressed in initial capital. No sales or rebalancing.
                unit=int(plan[4:])/100
                trades=[v*unit for v in signals[d]]
                assert not any((c,d,phase) in halts for c,t in zip(codes,trades) if t)
                cost=sum(trades)*rate
            assert cash-sum(trades)-cost>=-1e-12
            cash=max(0.,cash-sum(trades)-cost)
            if phase=='close' and allocation==.3 and bond=='sh511260' and fee_bp==5:
                for i,(c,v,px) in enumerate(zip(codes,trades,marks)):
                    ledger.append([plan,d,c,px,100*old[i],100*v,100*(old[i]+v),100*abs(v)*rate,100*cash])
            fees+=cost
            for i,(c,v,px) in enumerate(zip(codes,trades,marks)):
                if v:
                    assert (c,d,phase) not in halts
                    shares[i]+=v/px
                    fills.append((c,v,px))
            assert min(shares)>=0
        nav=cash+sum(q*prices[c][d]['close'] for c,q in zip(codes,shares))
        peak=max(peak,nav)
        mdd=max(mdd,1-nav/peak)
    effects=[100*sum(v*(prices[c][END]['close']/p-1) for c,v,p in fills if c==t) for t in codes]
    assert abs((nav-1)*100-sum(effects)-100*(dividend-fees))<1e-9
    return [plan,phase,allocation,bond,fee_bp,dates[0],len(dates),(nav-1)*100,mdd*100,
            len(blocked),cash*100,*effects,100*dividend,100*fees]


def main():
    audit()
    cases,ledger=[],[]
    for phase in ['close','open']:
        for weight in [.3,.2,.4,1.]:
            for bond in ['sh511260','sh511090']:
                for fee in [0,5,10]:
                    plans=['july','august','from_gap','target','target_reset','fresh_july','fresh_august','fresh_from_gap','fresh_target']
                    if weight==.3:
                        plans+=['buy_1','buy_2','buy_5']
                    for plan in plans:
                        cases.append(replay(plan,phase,weight,bond,fee,ledger))
    save('results.csv','plan fill target_fraction bond fee_bp start sessions return_pct mdd_pct blocked end_cash_pct_initial nasdaq_pp sp500_pp lowvol_pp gold_pp bond_pp distributions_pp fee_pp',cases)
    save('orders.csv','plan date code px before_pct_initial trade_pct_initial after_pct_initial fee_pct_initial cash_after_basket_pct_initial',ledger)
    print('PASS',len(cases),'cases')


if __name__=='__main__':
    main()
