"""Compute apples-to-apples monthly returns and fee sensitivity after applying verified halts."""
import csv
import sys
from pathlib import Path
from math import prod, isclose

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'audit'))
from check import START, LABELS, signals, market_data, simulate
from recheck_halts import load_halts


def write(name, headers, data):
    with (HERE/name).open('w',encoding='utf-8-sig',newline='') as f:
        w = csv.writer(f,lineterminator='\n')
        w.writerow(headers.split())
        w.writerows(data)


def main():
    books,_,_,_ = signals()
    quotes = market_data(books)
    halts = set(load_halts())
    books['initial'] = {START:books['sany'][START]}
    controls = {'sany':'initial','white':'CSI300_ETF','allweather':'allweather_fixed'}
    names = dict(LABELS,initial='三羊第172期持有')
    fees, monthly = [], []
    with (HERE.parent/'audit/halts_results.csv').open(encoding='utf-8-sig') as f:
        refs = {(r['样本'],r['成交价'],r['情景']):float(r['收益%']) for r in csv.DictReader(f)}
    for fill in ['open','close']:
        for bp in [0,3,5,6,10]:
            calc = {k:simulate(book,fill,quotes,'prior_mark',halts,fee=bp/10000)
                    for k,book in books.items()}
            for k,ctrl in controls.items():
                ret = calc[k][0][0]
                hold = calc[ctrl][0][0]
                fees.append([names[k],fill,bp,f'{ret:.6f}',f'{calc[k][0][1]:.6f}',names[ctrl],
                             f'{hold:.6f}',f'{ret-hold:.6f}'])
            if bp!=5:
                continue
            for k,(stats,_,nav,_) in calc.items():
                key = (names['sany'],fill,'same_start') if k=='initial' else (names[k],fill,'strict')
                assert isclose(stats[0],refs[key],abs_tol=1e-8)
                last = {d[:7]:d for d in nav}
                start = None
                returns = []
                for month,d in last.items():
                    def gain(account):
                        path = calc[account][2]
                        return 100*(path[d][0]/(path[start][0] if start else 1)-1)
                    r,b = gain(k),gain('CSI300_ETF')
                    peer = controls.get(k)
                    returns.append(1+r/100)
                    monthly.append([names[k],fill,month,start or '初始资金',d,f'{r:.6f}',f'{r-b:.6f}',
                                    names.get(peer,''), f'{r-gain(peer):.6f}' if peer else '',
                                    '部分' if month in ('2026-06','2026-12') else '完整'])
                    start=d
                assert abs(100*(prod(returns)-1)-stats[0])<1e-9
    write('fees.csv','样本 成交价 单边万分之几 收益% 最大回撤% 对照 对照收益% 相对对照百分点',fees)
    write('monthly.csv','样本 成交价 月份 基准日 期末日 收益% 较510300百分点 对照 较对照百分点 月份覆盖',monthly)
    print(f'PASS {len(fees)} fee rows and {len(monthly)} monthly rows')


if __name__=='__main__':
    main()
