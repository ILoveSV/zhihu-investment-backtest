"""Offline pension sleeve reconstruction and next-session experiments. Python 3.9+."""
import csv
import json
import hashlib
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = json.loads((ROOT/'dot记录/银行螺丝钉_养老金第67至94期.json').read_text(encoding='utf-8'),
                  parse_float=D)
START = '2026-06-08'
CHECK = '2026-12-21'
END = '2026-12-25'
LABEL = '正文日期_北京时间'
INIT = DATA['起始既有证券份额']
FINAL = DATA['账户后段快照']
CODES = [r['代码'] for r in INIT['持仓']]
OLD = {r['代码']:r['份额'] for r in INIT['持仓']}
NAMES = {r['名称']:r['代码'] for r in INIT['持仓']}
REPORTED = {NAMES[r['名称']]:r['市值_元'] for r in FINAL['期末股基']}
ZERO = D(0)


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def save(name,header,rows):
    with (HERE/name).open('w', encoding='utf-8', newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(header.split())
        w.writerows(rows)


def cents(x):
    return D(x).quantize(D('.01'),ROUND_HALF_UP)


def pct(x):
    return (100*x).quantize(D('.0001'),ROUND_HALF_UP)


assert hashlib.sha256((HERE/'nav.csv').read_bytes()).hexdigest() == (
    '79d7f1d7a4b2ee24d69bce15e6c3e332c948866255342b6f0a5fff43090081a6')
NAV = {r['date']:{k:D(r[k]) for k in CODES} for r in read_csv(HERE/'nav.csv')}
DAYS = list(NAV)
assert DAYS==[r['date'] for r in read_csv(ROOT/'baseline/quotes/sh510300.csv')
              if START<=r['date']<=END]
assert len(DAYS)==138 and DAYS.index(CHECK)==133
assert INIT['时点_北京时间']==START and FINAL['截至_北京时间']==CHECK
for r in INIT['持仓']:
    assert NAV[START][r['代码']]==r['净值']
    assert cents(r['净值']*r['份额'])==r['市值_元']
assert sum(REPORTED.values())==FINAL['股票基金市值_元']
POSTS = DATA['记录']
assert [r['期号'] for r in POSTS]==list(range(67,95))
BUYS = {}
for r in POSTS:
    amounts = r['养老金当期列出的买入金额_元']
    # Simulate only explicit buys. Unlisted values remain null in the source.
    buys = {DATA['较早明确给出的代码'][name]:D(v) for name,v in amounts.items() if v}
    assert sum(buys.values())==r['明列买入金额小计_元']
    BUYS[r[LABEL]]=buys
assert len(BUYS)==28 and sorted(BUYS)==list(BUYS)
TOTAL = sum(sum(t.values()) for t in BUYS.values())
assert TOTAL==8419 and TOTAL-sum(BUYS['2026-12-22'].values())==7888
SALES = {s[LABEL]:D(s['证券份数']) for s in DATA['A500自报分批卖出'] if s[LABEL]>START}
for s in DATA['A500自报分批卖出']:
    if s[LABEL]>START:
        assert cents(NAV[s[LABEL]]['022942']*s['证券份数'])==s['图示卖出回收款_元']
assert set(SALES)=={'2026-06-23','2026-06-30'}
DIV = {r['除息日']:(r['份额代码'],r['每份现金分红_元'])
       for r in DATA['账户四只基金的窗内分红证据']}
assert len(DIV)==5 and set(DIV)<=set(DAYS)
# A calculated cash pool in the author's plan display, not bank cash.
PLANNED = D(FINAL['总计划额度_元'])
SUBSCRIBED = D(FINAL['截至第94期累计投入_元'])-TOTAL
INITIAL_CASH = PLANNED-SUBSCRIBED+sum(r['图示卖出回收款_元']
                                     for r in DATA['A500自报分批卖出'] if r[LABEL]<START)
assert INITIAL_CASH==D('13984.96') and INITIAL_CASH-7888+D('872.80')==D('6969.76')


def simulate(name,lag=1,seed=True,allocation='reported',sell=True,rate=ZERO,div_mode='reinvest'):
    initial = OLD.copy() if seed else dict.fromkeys(CODES,ZERO)
    units = initial.copy()
    starting_cash = INITIAL_CASH if seed else D(12000)
    cash = starting_cash
    plan = {DAYS[DAYS.index(d)+lag]:d for d in BUYS}
    assert len(plan)==len(BUYS) and (seed or (lag>0 and not sell))
    paid, redeemed, income = (dict.fromkeys(CODES,ZERO) for _ in range(3))
    ledger, results, funds, path = [], [], [], []
    peak, drawdown = ZERO, ZERO
    for d in DAYS:
        price = NAV[d]
        if d in DIV:
            k, per_share = DIV[d]
            amount = cents(units[k]*per_share)
            shares = cents(amount/price[k]) if div_mode=='reinvest' else ZERO
            if div_mode=='cash':
                income[k]+=amount
                cash+=amount  # includes receivables; uninvested cash always covers purchases
            units[k]+=shares
            ledger.append([name,'',d,k,div_mode,price[k],amount,shares,units[k]])
        if d in plan:
            post = plan[d]
            assert post<=d and (not lag or post<d)
            if sell and post in SALES:
                k = '022942'
                shares = SALES[post]
                money = cents(shares*price[k])
                units[k]-=shares
                cash+=money
                redeemed[k]+=money
                ledger.append([name,post,d,k,'redeem',price[k],money,-shares,units[k]])
            if allocation=='reported':
                buy = BUYS[post]
            elif allocation=='equal':
                buy = dict.fromkeys(CODES,sum(BUYS[post].values())/4)
            elif allocation=='expost':
                # Use final fund totals as a diagnostic only. Keep each week's budget exact.
                cumulative = sum(paid.values())+sum(BUYS[post].values())
                buy = {k:cents(cumulative*sum(v.get(k,0) for v in BUYS.values())/TOTAL)-paid[k]
                       for k in CODES[:-1]}
                buy[CODES[-1]] = sum(BUYS[post].values())-sum(buy.values())
                assert all(m>0 for m in buy.values())
            else:
                assert allocation=='none'
                buy = {}
            for k,money in buy.items():
                assert money<100000
                shares = cents(cents(money/(1+rate))/price[k])
                paid[k]+=money
                units[k]+=shares
                cash-=money
                ledger.append([name,post,d,k,'buy',price[k],money,shares,units[k]])
        assert min(units.values())>=0 and cash>=0 and starting_cash>=sum(paid.values())
        values = {k:cents(units[k]*price[k]) for k in CODES}
        fund = sum(values.values())
        total = cash+fund
        if d==START:
            start = total
        peak = max(peak,total)
        drawdown = max(drawdown,1-total/peak)
        path.append(total)
        if d in (CHECK,END):
            gain = ZERO
            for k in CODES:
                basis = cents(initial[k]*NAV[START][k])
                pnl = values[k]+redeemed[k]+income[k]-paid[k]-basis
                gain+=pnl
                observed = REPORTED[k] if d==CHECK and name=='posted' else ''
                funds.append([name,d,k,basis,paid[k],redeemed[k],income[k],units[k],
                              values[k],pnl,observed,values[k]-observed if observed!='' else ''])
            assert total-start==gain
            assert cents(start+gain)==total
            results.append([name,d,start,sum(paid.values()),sum(redeemed.values()),
                            sum(income.values()),fund,cash,total,gain,pct(gain/start),pct(drawdown)])
    if allocation=='expost':
        assert all(paid[k]==sum(v.get(k,0) for v in BUYS.values()) for k in CODES)
    return results,funds,ledger,path


def main():
    cases = {
        'posted':dict(lag=0),
        'delayed':dict(),
        'hold':dict(sell=False,allocation='none'),
        'keep_a500':dict(sell=False),
        'equal':dict(allocation='equal'),
        'cash_div':dict(div_mode='cash'),
        'fee_10bp':dict(rate=D('.001')),
        'new':dict(seed=False,sell=False),
        'new_equal':dict(seed=False,sell=False,allocation='equal'),
        'new_fee_10bp':dict(seed=False,sell=False,rate=D('.001')),
        'equal_fee_10bp':dict(seed=False,sell=False,rate=D('.001'),allocation='equal'),
        'new_lag2':dict(seed=False,sell=False,lag=2),
        'equal_lag2':dict(seed=False,sell=False,lag=2,allocation='equal'),
        'new_lag3':dict(seed=False,sell=False,lag=3),
        'equal_lag3':dict(seed=False,sell=False,lag=3,allocation='equal'),
        'expost_mix':dict(seed=False,sell=False,allocation='expost'),
    }
    results, details, ledger, paths = [],[],[],[]
    for name,kwargs in cases.items():
        rows, funds, events, path = simulate(name,**kwargs)
        results.extend(rows)
        paths.append(path)
        details.extend(funds)
        if name in ('posted','delayed','new'):
            ledger.extend(events)
    assert [r[-1] for r in details[:4]]==[0,0,0,D('-1.04')]
    assert results[0][8] == FINAL['账户资产_元']-D('1.04')
    # Rebuild the low-volatility sleeve at full precision. All three ex dates
    # fall between disclosed purchases. Distinguish missing data from rounding.
    k = '022897'
    precise = OLD[k]
    for d in DAYS[:DAYS.index(CHECK)+1]:
        if d in DIV and DIV[d][0]==k:
            precise *= 1+DIV[d][1]/NAV[d][k]
        precise += BUYS.get(d,{}).get(k,0)/NAV[d][k]
    print('022897, no intermediate rounding:',cents(precise*NAV[CHECK][k]))
    print('022897, gap vs reported in units:',cents(REPORTED[k]/NAV[CHECK][k]-details[3][7]))
    assert all(r[3]==(7888 if r[1]==CHECK else 8419)
               for r in results if r[0]!='hold')
    save('results.csv','case date start purchases redemptions cash_div funds cash assets pnl return_pct mdd_pct',results)
    save('attribution.csv','case date fund initial purchases redemptions cash_div units value pnl reported gap',details)
    save('events.csv','case post_date nav_date fund event nav amount unit_change units',ledger)
    save('daily.csv','date '+' '.join(cases),zip(DAYS,*paths))
    print('Checked',len(results),'cases x dates,',len(ledger),'events,',len(DAYS),'NAV dates')


if __name__=='__main__':
    main()
