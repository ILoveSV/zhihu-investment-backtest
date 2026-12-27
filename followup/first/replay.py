"""Reader-side simulations from stock positions. No network calls."""
from pathlib import Path
from collections import defaultdict
from bisect import bisect_right
import csv,io,sys

HERE=Path(__file__).resolve().parent
C,W,M,Z,V,L='sz300750 sz000858 sz002714 sz000063 sz000002 sz300136'.split()
FIRST='2020-03-11'
SECOND='2020-05-15'
LAST='2021-05-21'
END='2026-12-25'
PART={Z:.10,V:.11,L:.20}
CARD={C:.6901,W:.3099}
STARTS=[LAST,'2025-12-26','2026-06-12']
src=(HERE.parents[1]/'dot记录/老倌慢谈_雪球一期二期调仓.md').read_text().split('## 二期')[0]
assert all(token in src for token in ('ZH2125021','62.42→69.01','20.4→30.99','SZ300750 0→40','SZ002714 0→45'))


def read(name):
    with (HERE/name).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))


def save(name,header,data):
    buf=io.StringIO()
    writer=csv.writer(buf,lineterminator='\n')
    writer.writerow(header.split())
    for r in data:
        assert len(r)==len(header.split())
        writer.writerow([round(x,9) if isinstance(x,float) else x for x in r])
    if '--check' in sys.argv:assert (HERE/name).read_bytes()==buf.getvalue().encode(),name
    else:(HERE/name).write_bytes(buf.getvalue().encode())


bars={r['date']:r for r in read('prices.csv')}
days=list(bars)
assert len(days)==1651 and days[-1]==END and days==sorted(days)
assert [days[bisect_right(days,s)] for s in ['2020-03-10','2020-05-14','2021-05-20']]==[FIRST,SECOND,LAST]
events=defaultdict(list)
for r in read('events.csv'):
    assert days[days.index(r['ex'])-1]==r['record']
    events[r['ex']].append((r['ticker'],float(r['cash_per_ten'])/10,1+float(r['new_per_ten'])/10))
assert len(events)==22 and events['2023-04-26']==[(C,2.52,1.8)]
assert abs(events['2025-01-24'][0][1]-1.23)<1e-10 and abs(events['2026-04-22'][0][1]-6.957)<1e-10


def px(d,c,k):
    item=bars[d][c+'_'+k]
    if item=='': # One suspension, marked at previous close, no orders.
        assert (c,d,k)==(Z,'2021-03-31','close')
        item=bars['2021-03-30'][c+'_close']
    return float(item)


def simulate(entry,mode,phase,bp,orders,parts):
    s=[entry,mode,phase,bp]
    fee=bp/10000
    target={C:.5,W:.5} if mode.startswith('equal') else CARD
    if mode=='catl_only':target={C:1.}
    if mode=='wine_only':target={W:1.}
    schedule={entry:target}
    if mode.startswith('cards'):
        schedule={FIRST:{C:.40,W:.15,M:.45},SECOND:PART,LAST:CARD}
    if mode.endswith('semi'):
        for d in days[days.index(entry)+1:]:
            if d[5:7] in ('01','07') and d[:7]!=days[days.index(d)-1][:7]:
                schedule[d]=target
    cash=peak=1.
    peak_day=entry
    worst=['','']
    dd=0.
    units=defaultdict(float)
    paid=defaultdict(float)
    flow=defaultdict(float)
    commission=stamp=gross=0.
    for d in days[days.index(entry):]:
        for c,per,mult in events.get(d,[]):
            if units.get(c,0):
                income=units[c]*per
                paid[c]+=income
                cash+=income
                units[c]*=mult
        if d in schedule:
            specified=schedule[d]
            keys=sorted(set(units)|set(specified))
            p={c:px(d,c,phase) for c in keys}
            old={c:units[c]*p[c] for c in keys}
            prev=days[days.index(d)-1]
            assert all(abs(p[c]/px(prev,c,'close')-1)<.0999 for c in keys), (d,keys)
            base=cash+sum(old.values())
            tax=.001 if d<'2023-08-28' else .0005
            invest=base
            for _ in range(14):
                if d==SECOND and mode.startswith('cards'):
                    pool=invest-old[C]-old[W]
                    # The unchanged positions are left untouched. Compare a cap
                    # on purchases at the card's 41% vs deploying available proceeds.
                    if mode=='cards_cap':pool=min(pool,invest*.41)
                    assert pool>0
                    goal={C:old[C],W:old[W],**{c:pool*w/.41 for c,w in PART.items()}}
                else:
                    goal={c:invest*w for c,w in specified.items()}
                trade={c:goal.get(c,0.)-old[c] for c in keys}
                comm=fee*sum(abs(v) for v in trade.values())
                levy=tax*sum(max(0,-v) for v in trade.values())
                invest=base-comm-levy
            cash=base-sum(goal.values())-comm-levy
            assert cash>=-1e-11
            cash=max(cash,0.)
            commission+=comm
            stamp+=levy
            for c,x in trade.items():
                flow[c]+=x
                if d!=entry:gross+=abs(x)/base
                if abs(x)>1e-13 and bp==5:
                    orders.append([*s,d,c,p[c],x,abs(x)*fee,max(-x,0)*tax,goal.get(c,0)/invest])
            units=defaultdict(float,{c:v/p[c] for c,v in goal.items()})
        nav=cash+sum(n*px(d,c,'close') for c,n in units.items())
        if nav>peak:peak,peak_day=nav,d
        if 1-nav/peak>dd:dd=1-nav/peak;worst=[peak_day,d]
    price=0.
    for c in flow:
        val=units.get(c,0)*float(bars[END][c+'_close'] or 0)
        price+=val-flow[c]
        if bp==5:parts.append([*s,c,(val-flow[c])*100,paid[c]*100,val/nav*100])
    assert abs(nav-1-price-sum(paid.values())+commission+stamp)<1e-10
    if mode in ('card','equal','catl_only','wine_only'):
        # Reconstruct on a second path for static holdings, using old-share amounts.
        terminal=0
        for c,w in target.items():
            n=w/((1+fee)*px(entry,c,phase))
            for day in sorted(events):
                for ticker,div,mult in events[day]:
                    if ticker==c and day>entry:
                        terminal+=n*div
                        n*=mult
            terminal+=n*px(END,c,'close')
        assert abs(terminal-nav)<1e-10
    return [*s,len(days)-days.index(entry),len(schedule)-1,(nav-1)*100,dd*100,*worst,
            price*100,sum(paid.values())*100,commission*100,stamp*100,gross*100,cash/nav*100]


def main():
    orders,parts,out=[],[],[]
    for entry in STARTS+[FIRST]:
        modes=['card','equal','card_semi','equal_semi','catl_only','wine_only'] if entry!=FIRST else ['cards_cap','cards_all']
        for mode in modes:
            for phase in ('open','close'):
                for bp in (0,5,10):
                    out.append(simulate(entry,mode,phase,bp,orders,parts))
    hdr='entry strategy phase fee_bp '
    save('results.csv',hdr+'days resets return_pct mdd_pct peak trough price_pp cash_div_pp fees_pp stamp_pp gross_after_entry_pct final_cash_pct',out)
    save('orders.csv',hdr+'date code price signed_amount commission stamp weight_after',orders)
    save('parts.csv',hdr+'code price_pp cash_div_pp final_weight_pct',parts)
    print('PASS',len(out),'cases',len(orders),'order legs')


if __name__=='__main__':main()
