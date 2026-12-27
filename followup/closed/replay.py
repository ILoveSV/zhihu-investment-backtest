"""ZH545020. Run locally with Python 3.9+, no download required."""
import sys
from collections import defaultdict
from fetch import HERE,BEGIN,END,BANK,BUILD,BROKERS,SMALL,GREE,CODES,csv,io

def read(f):
    with (HERE/f).open() as t:return list(csv.DictReader(t))

def emit(f,rows):
    b=io.StringIO()
    w=csv.writer(b,lineterminator='\n')
    for row in rows:w.writerow([round(x,9) if isinstance(x,float) else x for x in row])
    if '--tencent' in sys.argv and f=='nav.csv':return
    if '--check' in sys.argv:assert (HERE/f).read_text()==b.getvalue(),f
    else:(HERE/f).write_text(b.getvalue())

days=[r['day'] for r in read('initial.csv')]
assert days==sorted(set(days)) and days[0]==BEGIN and days[-1]==END
quotes=defaultdict(dict)
for f in ('initial.csv','basket.csv'):
    for r in read(f):
        for c in CODES:
            if r.get(c+'_open'):quotes[r['day']][c]=tuple(float(r[c+'_'+k]) for k in ('open','close'))
if '--tencent' in sys.argv:
    assert '--check' in sys.argv
    for r in read('diff.csv'):
        key=r['day'];c=r['code']
        assert quotes[key][c]==(float(r['open']),float(r['close']))
        quotes[key][c]=(float(r['tencent_open']),float(r['tencent_close']))
events=defaultdict(list)
for r in read('events.csv'):
    assert r['pay']==r['ex'] and days[days.index(r['ex'])-1]==r['record']
    events[r['ex']].append((r['code'],float(r['stock']),float(r['dividend'])))
# Transcription of executed cards only. Each tuple = date, affected symbols,
# percent targets, reference prices. Unlisted positions remain unchanged.
cards=[
(BEGIN,[BANK],[100],[17.21]),
('2016-07-11',[BANK,BUILD],[0,100],[15.27,5.39]),
('2016-07-12',[BUILD,*BROKERS],[20]*5,[5.37,18.04,6.33,16.54,13.60]),
('2016-09-29',[BUILD,*BROKERS,*SMALL],[0]*5+[1]*5+[8,8,9],
 [6.12,17.74,6.26,16.25,12.75,17.88,6.44,7.72,6.80,7.42,9.58,5.95,7.75]),
('2016-10-24',['sh600078'],[8],[7.08]),
('2018-10-26',[*SMALL,GREE],[0]*8+[2],[13.66,2.57,4.25,3.10,3.75,9.49,3.03,3.73,39.55])]
# Distribution-card reference prices in chronological order. Used only for
# a diagnostic to test the simulated platform's possible reinvestment rule.
card_div_price=dict(zip(['2016-06-06','2016-08-19','2017-06-01','2017-06-08','2017-06-14',
                         '2017-06-29','2017-08-17','2018-05-03','2018-05-09','2018-06-13',
                         '2018-06-26','2018-07-09','2019-02-25'],
                        [15.54,17,8.57,5.91,11.94,8.39,5.47,13.96,6.31,3.94,16.01,4.03,44.96]))
published=[.9,.46,.84,4.19,.6,10.12,4.74,5.03]
ledger=[['rule','day','code','target_pct','price','before_shares','after_shares','traded','fees']]
weights=[['rule','code','card_pct','model_pct']]
attribution=[['rule','code','price_pnl','dividend','fees','net_pnl']]
summary=[['variant','rule','bps','return_pct','max_dd_pct','peak','trough','gross_div','commission','stamp','gross_traded','stock_pct_end','stale_days']]
daily=[['date','main_open','main_close','bank_open','card_reference','card_drip']]+[[d] for d in days]

def run(rule='open',variant='main',bps=5):
    reference=rule.startswith('card')
    track=variant=='main' and (bps==5 or reference)
    assert not reference or bps==0
    fee=bps/1e4
    tax=0 if reference else .001
    orders={}
    for i,(s,cs,w,p) in enumerate(cards):
        if (variant=='bank' and i) or (variant=='skip_add' and i==4):continue
        d=s if reference else days[days.index(s)+1]
        assert len(cs)==len(w)==len(p)
        orders[d]=(s,dict(zip(cs,[a/100 for a in w])),dict(zip(cs,p)))
        if variant=='no_gree' and i==5:orders[d][1][GREE]=0
    cash=1.
    n=dict.fromkeys(CODES,0.)
    flows,div,cost=[dict.fromkeys(CODES,0.) for _ in range(3)]
    peak=1.;peakday=high=low=BEGIN
    dd=traded=stamp=0.
    nav=[];last={};stale=0;actions=0
    for day in days:
        q=quotes[day]
        for c,split,pay in events[day]:
            if n[c]:actions+=1
            cash+=n[c]*pay
            div[c]+=n[c]*pay
            extra=n[c]*pay if rule=='card_drip' and n[c] else 0
            n[c]*=1+split
            if extra:
                cash-=extra
                n[c]+=extra/card_div_price[day]
                flows[c]+=extra
                traded+=extra
        if day in orders:
            s,target,ref=orders[day]
            assert set(target)<=q.keys()
            if not reference:assert not any(n[c] and c not in q for c in CODES)
            px=last.copy()
            px.update({c:p[int(rule=='close')] for c,p in q.items()})
            if reference:px.update(ref)
            if not reference:
                for c in target:
                    if c in last:assert abs(px[c]/last[c]-1)<(.05 if c=='sz000737' else .099)
            pre=cash+sum(v*px[c] for c,v in n.items() if v)
            if s=='2018-10-26' and track:
                for c,w in zip(SMALL,published):
                    weights.append([rule,c,w,100*n[c]*px[c]/pre])
            # Solve post-cost NAV by fixed point for trades sized at target weights.
            post=pre
            for _ in range(12):
                changes={c:w*post-n[c]*px[c] for c,w in target.items()}
                fees={c:abs(v)*fee+max(-v,0)*tax for c,v in changes.items()}
                post=pre-sum(fees.values())
            for c,v in changes.items():
                before=n[c]
                n[c]=target[c]*post/px[c]
                flows[c]+=v
                cost[c]+=fees[c]
                cash-=v+fees[c]
                stamp+=max(-v,0)*tax
                traded+=abs(v)
                if track:ledger.append([rule,day,c,100*target[c],px[c],before,n[c],v,fees[c]])
            assert cash>=-1e-10
        last.update({c:p[1] for c,p in q.items()})
        if any(v and c not in q for c,v in n.items()):stale+=1
        val=cash+sum(v*last[c] for c,v in n.items() if v)
        nav.append(val)
        if val>peak:peak,peakday=val,day
        if val/peak-1<dd:dd,high,low=val/peak-1,peakday,day
    if variant=='main':assert actions==13
    if track or (variant=='bank' and rule=='open' and bps==5):
        for row,x in zip(daily[1:],nav):row.append(x)
    total=0.
    for c in CODES:
        gain=n[c]*last[c]-flows[c]
        net=gain+div[c]-cost[c]
        total+=net
        if track:attribution.append([rule,c,gain,div[c],cost[c],net])
    assert abs(val-1-total)<1e-10
    summary.append([variant,rule,bps,100*total,100*dd,high,low,sum(div.values()),traded*fee,stamp,traded,100*(val-cash)/val,stale])
for v in ('main','bank','skip_add','no_gree'):
    for r in ('open','close'):run(r,v)
for k in (0,10):
    for r in ('open','close'):run(r,bps=k)
run('card',bps=0)
run('card_drip',bps=0)
for f,a in [('summary',summary),('nav',daily),('trades',ledger),('weights',weights),('pnl',attribution)]:emit(f+'.csv',a)
print(len(days),'calendar days,',sum(map(len,quotes.values())),'price pairs verified locally')
