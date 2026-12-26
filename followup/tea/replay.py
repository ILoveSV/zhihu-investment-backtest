"""Same start, different disclosure sets. The 11/10 upper limit is never a base-case trade."""
from pathlib import Path
import csv

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TEA = ROOT/'top10/tea'
BOUND = '2026-11-10'
FEE = .0005


def read(path):
    with path.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def write(name, header, rows):
    with (HERE/name).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(header.split())
        for row in rows:
            w.writerow(round(v, 8) if isinstance(v, float) else v for v in row)


def run(code, phase, label, changes, quotes, log):
    dates = list(quotes)
    moves = {dates[dates.index(d)+1]: d for d in changes}
    cash = peak = 1.
    shares = dd = 0.
    total = 0
    turnover = 0.
    for d in dates[dates.index(min(moves)):]:
        if d in moves:
            prior = moves[d]
            px = float(quotes[d][phase])
            before = cash + shares*px
            new = changes[prior]*before/px
            order = (new-shares)*px
            fee = abs(order)*FEE
            turnover += abs(order)
            cash -= order+fee
            shares = new
            assert abs(cash+shares*px-before+fee)<1e-12
            assert cash>=0 and shares>=0 and prior < d
            if log is not None:
                log.append([code,phase,label,prior,d,changes[prior],px,order,fee])
        value = cash+shares*float(quotes[d]['close'])
        peak = max(peak,value)
        dd = max(dd,1-value/peak)
        total += 1
    return [code,phase,label,min(moves),dates[-1],total,len(changes),turnover*100,(value-1)*100,dd*100]


def main():
    all_ten = {r['date']:float(r['weight']) for r in read(TEA/'observations.csv') if r['weight']}
    eight = {d:x for d,x in all_ten.items() if d >= '2026-08-24'}
    five = {d:x for d,x in eight.items() if d[5:] in ('08-24','08-26','08-31','11-17','12-17')}
    assert [len(five),len(eight),len(all_ten)]==[5,8,10] and BOUND not in all_ten
    assert list(five.values()) == [.95,.7,.71,.75,.60]
    dot = {'sh510300': [-9.15, -12.91, -9.51, -8.96], 'sz159915': [-24.10, -33.48, -24.67, -23.59]}
    rows, orders, grid = [], [], []
    for code in ('sh510210','sh510300','sz159915'):
        q = {r['date']:r for r in read(ROOT/'baseline/quotes'/(code+'.csv'))}
        assert list(q) == sorted(q) and max(q) == '2026-12-25'
        for phase in ('open','close'):
            scenarios = {'five':five, 'aug95':{min(five):.95}, 'aug70':{min(five):.70},
                         'five_cap':{**five, BOUND:.55}, 'eight':eight, 'eight_cap':{**eight, BOUND:.55},
                         'ten':all_ten, 'ten_cap':{**all_ten, BOUND:.55}, 'jun70':{min(all_ten):.70}}
            by_name = {}
            for name, targets in scenarios.items():
                row = run(code, phase, name, targets, q, orders)
                rows.append(row)
                by_name[name] = row
            if code in dot and phase == 'open':
                assert [round(r[-2],2) for r in list(by_name.values())[:4]] == dot[code]
            for r in read(TEA/'results.csv'):
                if r['ticker'] == code and r['fill']==phase and r['model'] in ('sampled','hold'):
                    row = by_name['ten' if r['model']=='sampled' else 'jun70']
                    assert all(abs(float(r[k])-x)<1e-6 for k,x in zip(['return_pct','mdd_pct'],row[-2:]))
            for label in ('five','eight','ten'):
                base = by_name[label][-2]
                hold = by_name['jun70' if label=='ten' else 'aug70'][-2]
                for weight in range(56):
                    v = run(code,phase,label,{**scenarios[label],BOUND:weight/100},q,None)
                    grid.append([code,phase,label,weight,v[-2],v[-1],v[-2]-base,v[-2]-hold])
                assert grid[-1][4] == by_name[label+'_cap'][-2]
    assert len(rows)==54 and len(grid)==1008
    write('results.csv', 'ticker fill model start end days moves turnover_pct return_pct mdd_pct', rows)
    write('orders.csv','ticker fill model disclosure date target px order fee',orders)
    write('grid.csv','ticker fill model assumed_pct return_pct mdd_pct vs_no_insert_pp vs_70_hold_pp',grid)


if __name__ == '__main__':
    main()
