"""Offline sensitivity test. Treat exposure disclosures as proxy targets, never as a trade history."""
import csv
import hashlib
import re
from bisect import bisect_right
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
END = '2026-12-25'
FEE = .0005
CODES = ('sh510210', 'sh510300', 'sz159915')


def read(path):
    with (ROOT/path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def save(path, fields, data):
    with (HERE/path).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(fields.split())
        w.writerows(data)


def extract():
    path = ROOT/'dot记录/茶话股经_总仓位原链合并.md'
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != 'efb90a2b181f92eff40030d0cc5ee86b862464f25dff0a20d048aaf5cd676297':
        raise ValueError('Use the Dot snapshot in the report, or the frozen tea_inputs.csv')
    ret = []
    for line in raw.decode().splitlines():
        if not re.match(r'^\| \d\d-\d\d ',line):
            continue
        d, label, ref, _ = [x.strip() for x in line.strip('|').split('|')]
        link = re.search(r'https://[^)]+',ref)[0]
        tag = 'number' if re.fullmatch(r'\d+%', label) else (
            'approx' if re.fullmatch(r'约\d+%',label) else 'boundary')
        nums = set(re.findall(r'\d+(?=%)',label))
        assert len(nums)==1
        ret.append(['2026-'+d,label,tag,int(nums.pop()),link])
    assert len({r[0] for r in ret}) == len({r[-1] for r in ret}) == len(ret) == 96
    save('tea_inputs.csv', 'date disclosure kind printed_pct link', ret)


def replay(code, quotes, days, phase, name, signals):
    # Date-only convention. Never use the same session, including intraday posts.
    by_day = {days[bisect_right(days,d)]:(d,w) for d,w in sorted(signals.items())}
    assert len(by_day)==len(signals)
    holdings = [d for d in days if '2026-06-23'<d<=END]
    assert min(by_day)==holdings[0] and max(by_day)<=holdings[-1] and len(holdings)==127
    cash, units, peak, dd = 1., 0., 1., 0.
    orders, exposure = [], []
    for d in holdings:
        q = quotes[d]
        if d in by_day:
            signal, weight = by_day[d]
            assert float(q['volume'])>0 and float(q['high'])>float(q['low'])
            assert signal<d and (code,d,phase) not in halts
            px = float(q[phase])
            nav = cash+units*px
            order = min(nav*weight-units*px, cash/(1+FEE))
            fee = abs(order)*FEE
            units += order/px
            cash -= order+fee
            assert cash>=-1e-12 and units>=0
            cash = max(0.,cash)
            orders.append((signal,d,px,order,fee))
        nav = cash+units*float(q['close'])
        peak = max(peak,nav)
        dd = max(dd,1-nav/peak)
        exposure.append(1-cash/nav)
    assert abs(1+sum(order*(float(quotes[END]['close'])/px-1)-fee
                     for _,_,px,order,fee in orders)-nav)<1e-10
    metrics = [(nav-1)*100,dd*100,sum(exposure)/len(exposure)*100,
               sum(abs(t[-2]) for t in orders)*100, sum(t[-1] for t in orders)*100, signals[min(signals)]*100]
    if name in ('hold','sampled'):
        ref = next(r for r in old if (r['ticker'],r['fill'],r['model'])==(code,phase,name))
        assert abs(metrics[0]-float(ref['return_pct']))<1e-6
        assert abs(metrics[1]-float(ref['mdd_pct']))<1e-6
    return [code,phase,name,len(signals),*[round(v,6) for v in metrics]]


def main():
    obs = read(HERE/'tea_inputs.csv')
    assert len(obs)==len({r['date'] for r in obs})==len({r['link'] for r in obs})==96
    legacy = {r['date']:float(r['weight']) for r in read('top10/tea/observations.csv') if r['weight']}
    days = sorted(r['date'] for r in read('baseline/quotes/sse_price_index.csv'))
    assert len([d for d in days if '2026-06-23'<=d<='2026-12-17'])==122
    assert {r['date'] for r in obs}-set(days)=={'2026-08-15'}
    all_obs = {r['date']:int(r['printed_pct'])/100 for r in obs}
    points = {r['date']:all_obs[r['date']] for r in obs if r['kind']!='boundary'}
    assert all(all_obs[d]==v for d,v in legacy.items())
    assert len(points)==76 and len(legacy)==10 and set(legacy)-set(points)=={'2026-10-28'}
    direct = {r['date']:points[r['date']] for r in obs if r['kind']=='number'}
    assert len(direct)==53
    cases = {'hold':{'2026-06-23':.70},'sampled':legacy,
             'direct_plus_legacy':{**legacy,**direct},'points':points,
             'points_plus_legacy':{**legacy,**points},'all_numbers':all_obs,
             'scaled_hold':{'2026-06-23':.49},'scaled_points':{d:w*.7 for d,w in points.items()}}
    results = []
    for code in CODES:
        quotes = {r['date']:r for r in read('baseline/quotes/'+code+'.csv')}
        assert not any(r['code']==code and '2026-06-24'<=r[k]<=END
                       for file,k in [('cash_dividends.csv','ex'),('splits.csv','date')]
                       for r in read('baseline/'+file))
        for phase in ('open','close'):
            for name,targets in cases.items():
                results.append(replay(code,quotes,days,phase,name,targets))
            # Diagnostic only: the target uses full-period information.
            target_avg = next(r[6] for r in results if r[:3]==[code,phase,'points'])
            lo, hi = 0., 1.
            for _ in range(30):
                m = (lo+hi)/2
                candidate = replay(code,quotes,days,phase,'matched_ex_post',{d:m for d in points})
                if candidate[6] < target_avg:
                    lo = m
                else:
                    hi = m
            assert abs(candidate[6]-target_avg)<.00001
            results.append(candidate)
    save('tea_results.csv','ticker fill model targets return_pct mdd_pct avg_close_exposure_pct gross_traded_pct_initial fees_pct_initial first_target_pct',results)
    print(len(results),'scenarios, all 12 legacy controls matched')


if __name__=='__main__':
    import sys
    if '--extract' in sys.argv:
        extract()
    old = read('top10/tea/results.csv')
    halts = {(r['ticker'],r['date'],r['phase'])
             for f in ('audit/halts.csv','baseline/additional_halts.csv') for r in read(f)}
    main()
