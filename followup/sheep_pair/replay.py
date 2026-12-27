"""Reproduce the two disclosed reset paths and separately specified controls."""
from bisect import bisect_right
import csv
from io import StringIO
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
START, HALF, END = '2026-01-05', '2026-06-12', '2026-12-25'
CODES = ('sh510310', 'sh513500', 'sh511090')
W = (.40, .40, .20)
MODES = ('ZH3185997', 'ZH3185998', 'cash_only', 'gap_5pp', 'relative_5pct')


def rows(path):
    with (ROOT/path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def save(file, columns, records):
    buf = StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(columns.split())
    for r in records:
        writer.writerow([round(x, 10) if isinstance(x, float) else x for x in r])
    value = buf.getvalue().encode('utf-8-sig')
    if '--check' in sys.argv:
        assert (HERE/file).read_bytes() == value, file
    else:
        (HERE/file).write_bytes(value)


def source_check():
    src = (ROOT/'dot记录/三羊开泰442_雪球两套平衡组合.md').read_text(encoding='utf8')
    blocks = src.split('## [')[1:]
    signals = {}
    for j, code in enumerate(MODES[:2]):
        block = next(x for x in blocks if code in x.splitlines()[0])
        trades = re.findall(r'^\| (20\d\d-\d\d-\d\d) [0-9:]+ \| ([^|]+) \|', block, re.M)
        cancelled, dividends = block.split('取消卡', 1)[1].split('送配卡：', 1)
        assert len(trades) == [24, 34][j]
        assert len(re.findall(r'20\d\d-\d\d-\d\d \d\d:\d\d:\d\d', cancelled)) == [7, 3][j]
        assert len(re.findall(r'\d\d:\d\d:\d\d', dividends)) == 10
        current = [(d,s) for d,s in trades if d >= '2025-12-31']
        signals[code] = [d for d,s in current]
        for _, s in current:
            if j==0:
                targets = dict(re.findall(r'(\d{6}) [0-9.]+→(\d+)%', s))
                assert tuple(float(targets[t[2:]])/100 for t in CODES) == W
            else:
                assert s.startswith('A40/U40/L20')
    assert signals == {'ZH3185997':['2025-12-31'], 'ZH3185998':['2025-12-31','2026-07-01']}
    return signals


signals = source_check()
calendar = [r['date'] for r in rows('baseline/quotes/sse_price_index.csv') if '2025-12-31'<=r['date']<=END]
days = calendar[1:]
assert len(days)==238 and len(set(days))==238 and days==sorted(days) and days[0]==START and days[-1]==END
assert len(days[days.index(HALF):])==134
prices = {}
for t in CODES:
    raw = [r for r in rows('baseline/quotes/'+t+'.csv') if START<=r['date']<=END]
    assert [r['date'] for r in raw] == days
    assert all(float(r['volume'])>0 and float(r['low'])>0 and float(r['high'])>float(r['low']) for r in raw)
    prices[t] = {r['date']:{p:float(r[p]) for p in ['open','close']} for r in raw}
halts = {(r['date'],r['phase']) for f in ('audit/halts.csv','baseline/additional_halts.csv')
         for r in rows(f) if r['ticker'] in CODES}
div = [(r['code'],r['ex'],r['pay'],float(r['cash'])) for r in rows('baseline/cash_dividends.csv')
       if r['code'] in CODES and START<=r['ex']<=END]
assert div == [('sh510310','2026-01-20','2026-01-23',.075)]
assert not any(r['code'] in CODES and START<=r['date']<=END for r in rows('baseline/splits.csv'))
_, EX, PAY, PER_SHARE = div[0]


def value(shares, marks):
    return sum(n*p for n,p in zip(shares,marks))


def order_values(old, cash, rate, cash_only):
    # The target is specified after fees. Dividend receivables cannot be invested.
    if cash_only:
        return [w*cash/(1+rate) for w in W]
    available = cash + sum(old)
    invested = available
    for _ in range(15):
        trades = [w*invested-a for w,a in zip(W,old)]
        updated = available - rate*sum(abs(v) for v in trades)
        if abs(updated-invested)<1e-14:
            return trades
        invested = updated
    raise ArithmeticError('fee iteration')


def simulate(mode, phase, fee_bp, extra_lag, july_phase=None, july_lag=None):
    fee = fee_bp/10000
    source = signals['ZH3185998' if mode in ('ZH3185998','cash_only') else 'ZH3185997']
    preset = {calendar[bisect_right(calendar,s)+(july_lag if s=='2026-07-01' and july_lag is not None else extra_lag)]:s
              for s in source}
    threshold = mode in ('relative_5pct','gap_5pp')
    assert not threshold or extra_lag==0
    cash, due, units = 1., 0., [0.]*3
    orders, nav, holdings, triggers = [], [], [], []
    blocked, gap_max = 0, 0.
    pending = None
    received = 0.
    for day in days:
        on_reset = preset.get(day)=='2026-07-01'
        fill_phase = july_phase if on_reset and july_phase else phase
        mark = [prices[t][day][fill_phase] for t in CODES]
        close = [prices[t][day]['close'] for t in CODES]
        if day == EX:
            due = units[0]*PER_SHARE
        if day == PAY:
            received = due
            cash += due
            due = 0.
        source_day = preset.get(day, pending)
        if source_day is not None:
            assert source_day < day
            if (day,fill_phase) in halts:
                assert threshold and day not in preset
                blocked += 1
                triggers.append((source_day,day,'blocked'))
            else:
                old = [n*p for n,p in zip(units,mark)]
                cash_only = mode=='cash_only' and source_day=='2026-07-01'
                trades = order_values(old,cash,fee,cash_only)
                pre = sum(old)+cash+due
                for j, amount in enumerate(trades):
                    units[j] += amount/mark[j]
                    cost = abs(amount)*fee
                    cash -= amount+cost
                    orders.append((source_day,day,CODES[j],mark[j],amount,cost,pre))
                triggers.append((source_day,day,'filled'))
                assert abs(cash)<1e-12 and min(units)>0
                cash = 0.
                if not cash_only:
                    assert all(abs(n*p/value(units,mark)-w)<1e-12 for n,p,w in zip(units,mark,W))
        total = value(units,close)+cash+due
        nav.append(total)
        actual = [n*p/total for n,p in zip(units,close)]
        holdings.append([day,total,cash,due,*actual])
        gaps = [abs(a-w) for a,w in zip(actual,W)]
        pending = None
        if sum(units)>0:
            gap_max = max(gap_max,max(gaps))
            limits = [.05*w if mode=='relative_5pct' else .05 for w in W]
            if threshold and day!=END and any(d>=limit for d,limit in zip(gaps,limits)):
                pending = day
    assert due==0
    # Independent terminal P&L from each signed purchase and sale, including cash dividends.
    rebuild = 1+received+sum(amount*(prices[t][END]['close']/price-1)-cost
                             for _,_,t,price,amount,cost,_ in orders)
    assert abs(rebuild-nav[-1])<1e-11
    peak = 1.
    mdd = 0.
    for v in nav:
        peak = max(peak,v)
        mdd = max(mdd,1-v/peak)
    gross = sum(abs(r[4])/r[6] for r in orders if r[0]!='2025-12-31')
    fees = sum(r[5] for r in orders)
    stats = [(nav[-1]-1)*100,mdd*100,(nav[-1]/nav[days.index(HALF)-1]-1)*100,
             len(orders)//3-1,blocked,gross*100,fees*100,gap_max*100]
    return stats,orders,holdings,triggers



def lot_sensitivity():
    """Use the repository's integer order engine with the two dated histories."""
    from collections import defaultdict
    from decimal import Decimal as D
    from importlib.util import module_from_spec, spec_from_file_location
    from types import SimpleNamespace
    spec = spec_from_file_location('lot_engine', ROOT/'lots/replay.py')
    engine = module_from_spec(spec)
    spec.loader.exec_module(engine)
    assert engine.LOT==100 and engine.RATE==D('0.0005')
    market = SimpleNamespace(days=calendar, bars=defaultdict(dict), books={},
                             halts=set(), dividends=defaultdict(list), splits=defaultdict(dict))
    for code in CODES:
        for r in rows('baseline/quotes/'+code+'.csv'):
            if r['date'] in calendar:
                market.bars[r['date']][code] = {k:D(r[k]) for k in ('open','close')}
    market.dividends[EX].append((CODES[0],D(str(PER_SHARE)),PAY))
    weights = {c:D(str(w)) for c,w in zip(CODES,W)}
    for name,current in signals.items():
        engine.LABELS[name] = name
        market.books[name] = {d:(d,weights) for d in current}
        assert all((calendar[bisect_right(calendar,d)],phase) not in halts
                   for d in current for phase in ('open','close'))
    records = []
    for capital in (50000,100000,500000,1000000):
        engine.CAPITAL = D(capital)
        for phase in ('open','close'):
            for method in engine.METHODS:
                for minimum in (D(0),D(5)):
                    pair = [engine.replay(market,m,phase,method,minimum) for m in MODES[:2]]
                    hold,reset = pair
                    i = days.index('2026-07-02')
                    assert all(r['收盘权益']==s['收盘权益'] for r,s in zip(hold[1][:i],reset[1][:i]))
                    assert all(r['日期']==START for r in hold[2])
                    flows = {(r['日期'],r['代码']):r['成交份额'] for r in reset[2]}
                    common = [flows.get((START,c),0) for c in CODES]
                    adjustments = [flows.get(('2026-07-02',c),0) for c in CODES]
                    returns = [(led[-1]['收盘权益']/D(capital)-1)*100 for _,led,_ in pair]
                    records.append([capital,phase,method,minimum,*common,*adjustments,
                                    *[round(v,8) for v in returns],round(returns[1]-returns[0],8),
                                    *[s['最大回撤_pct'] for s,_,_ in pair]])
    save('lots.csv','capital phase rounding min_fee initial510310 initial513500 initial511090 july510310 july513500 july511090 hold_pct reset_pct delta_pp hold_mdd_pct reset_mdd_pct',records)
    print('PASS',len(records),'integer-lot pairs')


def prior_controls():
    """Use previous close for share sizing, same cash priorities as the integer test."""
    ref = {c:{r['date']:float(r['close']) for r in rows('baseline/quotes/'+c+'.csv')} for c in CODES}
    rate = .0005
    output = []
    for phase in ('open','close'):
        pair = []
        for name in MODES[:2]:
            cash = 1.
            shares = [0.]*3
            paid = 0.
            july = [0.]*3
            for signal in signals[name]:
                d = calendar[bisect_right(calendar,signal)]
                assert (d,phase) not in halts
                prev = [ref[c][signal] for c in CODES]
                amount = cash+value(shares,prev)
                plan = [amount*w/p-n for w,p,n in zip(W,prev,shares)]
                for j in sorted(range(3),key=lambda j:(plan[j]>0,-prev[j],CODES[j])):
                    price = prices[CODES[j]][d][phase]
                    qty = min(plan[j],cash/(price*(1+rate)))
                    cash -= (qty+abs(qty)*rate)*price
                    shares[j] += qty
                    assert min(shares)>=0 and cash>=-1e-12
                    cash=max(0.,cash)
                    if signal=='2026-07-01':
                        july[j] = qty*price*100
                if signal=='2025-12-31':
                    assert d<EX and PAY<'2026-07-01'
                    paid = shares[0]*PER_SHARE
                    cash += paid
            pair.append((cash+value(shares,[ref[c][END] for c in CODES])-1)*100)
        output.append([phase,*pair,pair[1]-pair[0],*july])
    save('prior.csv','phase hold_pct reset_pct delta_pp net510310_pct_initial net513500_pct_initial net511090_pct_initial',output)


def run():
    summaries, primary, executed, events, attribution = [], [], [], [], []
    for phase in ('open','close'):
        for extra_lag in (0,1):
            for fee_bp in (0,5,10):
                cases = MODES if extra_lag==0 else MODES[:3]
                results = {m:simulate(m,phase,fee_bp,extra_lag) for m in cases}
                for mode,(stats,orders,holdings,triggers) in results.items():
                    summaries.append([mode,phase,fee_bp,extra_lag,*stats])
                    if fee_bp==5 and extra_lag==0:
                        primary += [[mode,phase,*r] for r in holdings]
                        executed += [[mode,phase,*r] for r in orders]
                        events += [[mode,phase,*r] for r in triggers]
                hold,reset,reinvest = [results[m] for m in MODES[:3]]
                assert hold[1] == reset[1][:3] == reinvest[1][:3]
                assert len(hold[1])==3 and len(reset[1])==6
                assert hold[2][:days.index(reset[1][3][1])] == reset[2][:days.index(reset[1][3][1])]
                # Isolate the effect of each July trade versus holding the original shares and cash.
                effects = []
                for _,_,t,px,amount,cost,_ in reset[1][3:]:
                    effects.append(amount*(prices[t][END]['close']/px-1)*100)
                july_fee = sum(r[5] for r in reset[1][3:])*100
                edge = reset[0][0]-hold[0][0]
                assert abs(sum(effects)-july_fee-edge)<1e-9
                attribution.append([phase,fee_bp,extra_lag,*effects,-july_fee,edge,
                                    reinvest[0][0]-hold[0][0],reset[0][0]-reinvest[0][0]])
    save('results.csv','mode phase fee_bp extra_lag return_pct mdd_pct since_jun12_pct resets blocked gross_after_initial_pct fees_pct_initial max_deviation_pp',summaries)
    save('orders.csv','mode phase signal fill code price signed_trade fee pre_nav',executed)
    save('events.csv','mode phase signal fill status',events)
    names = [phase+'_'+mode for phase in ['open','close'] for mode in MODES]
    daily = {d:{} for d in days}
    for mode,phase,d,v,*_ in primary:
        daily[d][phase+'_'+mode] = v
    save('daily.csv','date '+' '.join(names),[[d,*[daily[d][k] for k in names]] for d in days])
    shifts = []
    hold = simulate('ZH3185997','open',5,0)
    for delay in (0,1):
        for fill in ('open','close'):
            result,legs,history,_ = simulate('ZH3185998','open',5,0,fill,delay)
            assert legs[:3]==hold[1]
            assert history[:days.index(legs[3][1])]==hold[2][:days.index(legs[3][1])]
            shifts.append([legs[3][1],fill,*[r[4]*100 for r in legs[3:]],result[0],result[0]-hold[0][0]])
    save('timing.csv','july_day phase net510310_pct_initial net513500_pct_initial net511090_pct_initial return_pct delta_vs_hold_pp',shifts)
    save('delta.csv','phase fee_bp extra_lag w510310_pp w513500_pp w511090_pp incremental_fee_pp delta_pp cash_reinvestment_pp reweighting_pp', attribution)
    lot_sensitivity()
    prior_controls()
    print('PASS',len(summaries),'scenarios,',len(primary),'daily rows,',len(executed),'order legs')


if __name__=='__main__':
    run()
