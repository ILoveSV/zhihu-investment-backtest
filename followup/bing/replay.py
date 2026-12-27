"""One reported bank trade, unadjusted closes + cash dividends, no assumed subsequent orders."""
import csv
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NAMES = ['pa','cmb','etf']
EVENT, ENTRY, DELAY = '2026-01-14','2026-01-15','2026-01-16'
HALF, END = '2026-07-15','2026-12-25'
CAPITAL = D('700000')
BUDGETS = {
    'reported':[550000,150000,0],
    'equal':[350000,350000,0],
    'bank_etf':[0,0,700000],
    'pa_only':[700000,0,0],
    'cmb_only':[0,700000,0],
}
FEE = D('0.0005')


def money(x):
    return D(x).quantize(D('.01'),ROUND_HALF_UP)


def pct(x):
    return (100*x).quantize(D('.0001'),ROUND_HALF_UP)


def read(p):
    with p.open(encoding='utf-8-sig') as fp:
        return {r['date']:r for r in csv.DictReader(fp) if EVENT<=r['date']<=END}


def write(file,header,rows):
    with (HERE/file).open('w',encoding='utf-8',newline='') as fp:
        w=csv.writer(fp,lineterminator='\n')
        w.writerow(header.split())
        w.writerows(rows)


def quotes():
    px=read(HERE/'prices.csv')
    etf=read(ROOT/'baseline/quotes/sh512800.csv')
    assert list(px)==list(etf)==sorted(px)
    assert len(px)==231 and list(px)[:3]==[EVENT,ENTRY,DELAY] and max(px)==END
    for d,q in px.items():
        q.update(etf_open=etf[d]['open'],etf_close=etf[d]['close'],etf_div='0')
        for k in list(q):
            if k!='date':
                q[k]=D(q[k])
    assert {(d,k):r[k+'_div'] for d,r in px.items() for k in NAMES if r[k+'_div']}=={
        ('2026-06-12','pa'):D('.360'),('2026-09-24','pa'):D('.249'),
        ('2026-01-16','cmb'):D('1.013'),('2026-07-10','cmb'):D('1.003')}
    return px


def replay(px,entry,fill,model,fee,lot):
    budget=BUDGETS[model]
    assert sum(budget)==CAPITAL
    units,fees=[],[]
    cash=CAPITAL
    for k,b in zip(NAMES,budget):
        p=px[entry][k+'_'+fill]
        n=D(b)/(p*(1+fee))
        if lot:
            n=n//100*100
            cost=money(p*n*fee)
        else:
            cost=p*n*fee
        cash-=p*n+cost
        units.append(n)
        fees.append(cost)
    assert cash>=D('-0.000001')
    cash=max(cash,D(0))
    peak=CAPITAL
    dd=D(0)
    peak_date=entry
    dd_from=dd_to=entry
    income=[D(0)]*3
    summary,path,parts=[],[],[]
    for d,q in px.items():
        if d<entry:
            continue
        value=[]
        for i,k in enumerate(NAMES):
            # The prior trading session is the record date. Never pay a new ex-day buyer.
            if d>entry:
                amount=q[k+'_div']*units[i]
                income[i]+=money(amount) if lot else amount
            value.append(q[k+'_close']*units[i])
        equity=cash+sum(value)+sum(income)
        if equity>peak:
            peak,peak_date=equity,d
        if 1-equity/peak>dd:
            dd,dd_from,dd_to=1-equity/peak,peak_date,d
        path.append(money(equity))
        if d not in (HALF,END):
            continue
        capital_gain=D(0)
        for i,k in enumerate(NAMES):
            quote=px[entry][k+'_'+fill]
            if not units[i]:
                continue
            change=(q[k+'_close']-quote)*units[i]
            capital_gain+=change
            parts.append([model,fill,d,k,quote,units[i],money(fees[i]),money(change),
                          money(income[i]),money(change+income[i]-fees[i])])
        assert abs(CAPITAL+capital_gain+sum(income)-sum(fees)-equity)<D('.000001')
        # Illustrative terminal sale under the stated stock tax assumptions.
        sell=sum(money(v*fee) for v in value)
        stamp=money(sum(value[:2])*D('.0005'))
        div_tax=money(sum(income[:2])*D('.1'))
        net=equity-sell-stamp-div_tax
        summary.append([model,entry,fill,d,fee,lot,len(path),money(cash),money(sum(fees)),
                        money(capital_gain),money(sum(income)),money(equity),money(equity-CAPITAL),
                        pct(equity/CAPITAL-1),pct(dd),dd_from,dd_to,money(sell),stamp,div_tax,
                        pct(net/CAPITAL-1)])
    return summary,path,parts


def main():
    px=quotes()
    results,attribution,paths=[],[],{}
    for fill in ('open','close'):
        for model in BUDGETS:
            for entry,fee,lot in [(ENTRY,FEE,100),(ENTRY,FEE,0),(ENTRY,D(0),100),
                                  (DELAY,FEE,100)]:
                rows,path,parts=replay(px,entry,fill,model,fee,lot)
                results.extend(rows)
                if entry==ENTRY and lot==100 and fee==FEE:
                    paths[model+'_'+fill]=path
                    attribution.extend(parts)
                if model=='cmb_only':
                    assert rows[-1][10]==money(D('2.016' if entry==ENTRY else '1.003')*
                                                 parts[-1][5])
    assert len(results)==80 and all(len(p)==230 for p in paths.values())
    # Check the entire primary equity path independently by adding daily P&L
    # on the disclosed unit counts, starting from the fee-adjusted capital.
    for label,expected in paths.items():
        model,fill=label.rsplit('_',1)
        rows=[r for r in attribution if r[:3]==[model,fill,END]]
        units={r[3]:r[5] for r in rows}
        current=CAPITAL-sum(r[6] for r in rows)
        prev={k:px[ENTRY][k+'_'+fill] for k in units}
        for d,target in zip(list(px)[1:],expected):
            for k,n in units.items():
                now=px[d][k+'_close']
                current+=n*(now-prev[k]+px[d][k+'_div'])
                prev[k]=now
            assert money(current)==target,(label,d)
    assert paths['reported_open'][-1]==D('786777.75')
    assert paths['reported_close'][-1]==D('787883.57')
    write('results.csv','case entry fill end fee lot sessions residual_cash buy_fee price_pnl '
          'dividends equity pnl return_pct mdd_pct peak trough sell_fee stamp div_tax exit_return_pct',results)
    write('positions.csv','case fill end ticker fill_price units buy_fee price_pnl dividends pnl',attribution)
    write('daily.csv','date '+' '.join(paths),zip(list(px)[1:],*paths.values()))
    print('Verified',len(results),'cases x horizons and',len(paths),'daily paths')


if __name__=='__main__':
    main()
