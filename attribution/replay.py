"""Trace portfolio losses to securities, fees and purchases. Python 3.9+, offline."""
from pathlib import Path
import csv
from collections import defaultdict
from functools import lru_cache

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
YEAR, START, END = '2025-12-26', '2026-06-12', '2026-12-25'
FEE = .0005
NAMES = ('三羊开泰442', '宜昌白云飞', 'ETF策略研究')


def read(path):
    with (ROOT / path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def save(file, fields, rows):
    cols = fields.split()
    with (HERE/file).open('w', encoding='utf-8-sig', newline='') as f:
        out = csv.writer(f, lineterminator='\n')
        out.writerow(cols)
        for row in rows:
            assert len(row) == len(cols)
            out.writerow(round(v, 8) if isinstance(v, float) else v for v in row)


@lru_cache(None)
def quote(code):
    return {r['date']: r for r in read('baseline/quotes/' + code + '.csv')}


splits = {(r['date'], r['code']): float(r['new_per_old']) for r in read('baseline/splits.csv')}
div = {(r['ex'], r['code']): float(r['cash']) for r in read('baseline/cash_dividends.csv')}


def market():
    rows, allocation = [], []
    codes = ['sh510300', 'sz159915', 'sh510500', 'sh512100', 'sz159928', 'sh511520', 'sh512800',
             'sh510310', 'sh513500', 'sh511090']
    for start, end in [(YEAR, '2026-06-11'), (START, END), (YEAR, END)]:
        gains = {}
        for code in codes:
            px = quote(code)
            n = sum(start <= d <= end for d in px)
            assert n == {YEAR: 108 if end < START else 242, START: 134}[start]
            p, q = float(px[start]['open']), float(px[end]['close'])
            assert not any(c == code and start < d <= end for d, c in splits)
            dist = sum(v for (d,c),v in div.items() if c == code and start < d <= end)
            gains[code] = 100*((q+dist)/(p*(1+FEE))-1)
            rows.append([start, end, n, code, p, q, dist, gains[code]])
        if end == END:
            ref, = [float(r['收益_pct']) for r in read('followup/terms/shen.csv')
                    if (r['起始日'], r['成交价'], r['债券'], r['消费_pct'], r['债券_pct'])
                    == (start, 'open', 'sh511520', '35', '30')]
            weights = {'sh510300':.35, 'sz159928':.35, 'sh511520':.3}
            assert abs(sum(gains[c]*w for c,w in weights.items())-ref)<1e-7
            for c, w in weights.items():
                allocation.append([start, c, w*100, gains[c], gains[c]*w, ref])
    save('market.csv', '起始 期末 交易日 标的 首日开盘 末日收盘 每份分红 含费回报_pct', rows)
    save('allocation.csv', '起始 标的 权重_pct 标的收益_pct 贡献百分点 组合收益_pct', allocation)


def trace():
    orders, nav = defaultdict(list), defaultdict(dict)
    for r in read('audit/halts_orders.csv'):
        if r['情景']=='strict':
            orders[r['样本'], r['成交价'], r['日期']].append(r)
    for r in read('audit/halts_nav.csv'):
        if r['情景']=='strict':
            nav[r['样本'], r['成交价']][r['日期']] = float(r['收盘净值'])
    fee_runs = {(r['样本'], r['成交价'], r['单边万分之几']):float(r['收益%']) for r in read('report/fees.csv')}
    detail, summary = [], []
    for name in NAMES:
        for phase in ('open', 'close'):
            daily = nav[name, phase]
            assert len(daily) == 134 and min(daily)==START and max(daily)==END
            held, buys, sales, costs, income, mv = (defaultdict(float) for _ in range(6))
            count = 0
            for day in sorted(daily):
                for c in held:
                    held[c] *= splits.get((day,c), 1.)
                    income[c] += held[c]*div.get((day,c), 0.)
                for o in orders[name, phase, day]:
                    c = o['标的']
                    size, gross, fee = map(float, [o['份额'], o['成交额'], o['费用']])
                    assert abs(gross-float(o['价格'])*size)<1e-8 and abs(gross*FEE-fee)<1e-9
                    if o['方向'] == 'buy':
                        held[c] += size
                        buys[c] += gross
                    else:
                        assert o['方向'] == 'sell'
                        held[c] -= size
                        sales[c] += gross
                    costs[c] += fee
                    count += 1
                for c, qty in held.items():
                    assert qty >= -1e-9
                    mv[c] = qty*float(quote(c)[day]['close']) if abs(qty)>1e-10 else 0.
                pnl = {c: mv[c]+sales[c]+income[c]-buys[c]-costs[c] for c in held}
                assert abs(1+sum(pnl.values())-daily[day]) < 1e-8, (name, phase, day)
            for c in sorted(pnl, key=pnl.get):
                detail.append([name, phase, c, *[100*group[c] for group in (buys, sales, mv, income, costs, pnl)]])
            net = sum(pnl.values())*100
            zero = fee_runs[name,phase,'0']
            assert abs(net-fee_runs[name,phase,'5'])<1e-6
            summary.append([name, phase, count, len(pnl), net, sum(costs.values())*100, zero, zero-net])
    save('holdings.csv', '样本 成交价 代码 买入额 卖出额 期末市值 股息 费用 净贡献百分点', detail)
    save('costs.csv', '样本 成交价 笔数 代码数 含费收益_pct 手续费占本金_pct 零费重算收益_pct 零费改善百分点', summary)


def purchases():
    inputs = read('followup/terms/signals.csv')
    ref = read('followup/terms/monthly.csv')
    end = float(quote('sh510300')[END]['close'])
    rows = []
    for start in (YEAR, START):
        group = [r for r in inputs if r['起始日']==start and r['日程']=='窗首及后续月初']
        assert len(group) == (13 if start == YEAR else 7)
        total = extra = 0.
        for r in group:
            day = r['执行日']
            px = float(r['开盘价'])
            assert px == float(quote('sh510300')[day]['open']) and r['观察日'] < day
            dist = sum(v for (d,c),v in div.items() if c=='sh510300' and day<d<=END)
            gain = (end+dist)/(px*(1+FEE))-1
            add = 500*int(r['加投'])
            extra += add*gain
            total += (1000+add)*gain
            rows.append([start, day, px, dist, 1000+add, gain*100, (1000+add)*gain, add, add*gain])
        check = {r['方案']:float(r['盈亏元']) for r in ref if r['起始日']==start and
                 r['日程']=='窗首及后续月初' and r['成交价']=='open'}
        assert abs(check['线下1500']-total)<1e-5 and abs(check['固定1000']-total+extra)<1e-5
    save('purchases.csv', '起始 执行日 开盘价 持有期每份分红 含费支出元 单笔回报_pct 总盈亏元 加投元 加投盈亏元', rows)


if __name__=='__main__':
    market()
    trace()
    purchases()
    print('PASS 30 holding periods, 804 portfolio days, 20 purchases')
