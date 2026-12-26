"""Gree historical scenarios. All dates are local market dates, prices unadjusted."""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Gree 2020 annual report p.6, RMB, attributable earnings. Never used for trading.
EARNINGS = [26202787681.42, 24696641368.84, 22175108137.32]
SHARES = 6015730878
HORIZONS = ['2019-12-31', '2020-04-28', '2020-10-28', '2020-12-31']


def write(name, fields, rows):
    with (HERE / name).open('w', encoding='utf-8-sig', newline='') as stream:
        out = csv.writer(stream, lineterminator='\n')
        out.writerow(fields.split())
        for row in rows:
            out.writerow(round(x, 6) if isinstance(x, float) else x for x in row)


def main():
    with (HERE / 'prices.csv').open() as f:
        bars = {r['date']: {k: float(v) for k, v in r.items() if k != 'date'}
                for r in csv.DictReader(f)}
    days = list(bars)[2:]
    assert len(bars) == 290 and list(bars) == sorted(bars)
    assert list(bars)[1] == '2019-10-28' and days[0] == '2019-10-29'
    assert bars[days[0]]['open'] == 58.5 and days[-1] == HORIZONS[-1]
    assert {d: r['div'] for d, r in bars.items() if r['div']} == {'2020-06-11': 1.2, '2020-11-12': 1}
    assert all(0 < r['low'] <= r[k] <= r['high'] for r in bars.values() for k in ('open', 'close'))
    outputs, touches, financial = [], [], []
    for phase in ('open', 'close'):
        entry = bars[days[0]][phase]
        idx = bars[days[0]]['csi300_' + phase]
        peak, div, mdd = entry, 0., 0.
        for count, day in enumerate(days, 1):
            r = bars[day]
            div += r['div']
            value = r['close'] + div
            peak = max(peak, value)
            mdd = max(mdd, 1 - value/peak)
            if day in HORIZONS:
                stock = r['close']/entry - 1
                benchmark = r['csi300_close']/idx - 1
                outputs.append([phase, days[0], day, count, entry, r['close'], div, stock*100,
                                benchmark*100, (stock-benchmark)*100, (value/entry-1)*100, mdd*100])
    for level in (55*1.15, 55*1.20):
        for field in ('high', 'close'):
            hits = [d for d in days if bars[d][field] >= round(level, 2)]
            touches.append([level, field, hits[0], bars[hits[0]][field], sum(d <= HORIZONS[0] for d in hits),
                            len(hits), level*SHARES/1e8])
    for i, profit in enumerate(EARNINGS):
        year = 2018+i
        assumed = EARNINGS[0]*1.15**i
        cap = bars[str(year)+'-12-31']['close']*SHARES if i else None
        financial.append([year, profit/1e8, 100*((profit/EARNINGS[0])**(1/i)-1) if i else '',
                          assumed/1e8, assumed*10/1e8, assumed*10/SHARES,
                          profit*10/1e8, cap/1e8 if i else '', cap/profit if i else ''])
    assert len(outputs) == 8 and round(outputs[2][-2], 6) == round(100*((bars[HORIZONS[2]]['close']+1.2)/58.50-1), 6)
    write('horizons.csv', 'entry_phase start end days price end_close div price_pct csi300_price_pct excess_price_pp gross_pct gross_mdd_pct', outputs)
    write('levels.csv', 'level field first_date first_value days_to_2019_end_at_or_above days_to_2020_end_at_or_above implied_cap_yi', touches)
    write('earnings.csv', 'year actual_yi actual_cagr_pct if_15pct_yi if_15pct_10x_cap_yi if_15pct_10x_price actual_10x_cap_yi end_cap_yi end_expost_pe', financial)


if __name__ == '__main__':
    main()
