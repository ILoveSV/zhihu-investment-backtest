"""Two transparent reader experiments, separate from the account ranking."""
import csv
import io
import sys
from datetime import date
from decimal import Decimal as D, getcontext
from pathlib import Path

getcontext().prec = 32
HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / 'baseline'
END = '2026-12-25'
YEAR, HALF, EARLY = '2025-12-26', '2026-06-12', '2026-06-08'
FEE = D('0.0005')
INDEX = 'sh510300'
FUNDS = ('sh513050', 'sh513180')


def read(f):
    with f.open(encoding='utf-8-sig', newline='') as src:
        return list(csv.DictReader(src))


def save(file, rows, check):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=rows[0].keys(), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    data = out.getvalue().encode('utf-8-sig')
    if check:
        assert (HERE/file).read_bytes() == data, file
    else:
        (HERE/file).write_bytes(data)


def cal(start):
    return sorted(day for day in PRICES[INDEX] if start <= day <= END)


def monthly(days):
    start = date.fromisoformat(days[0])
    result = []
    for i in range(12):
        y, m = divmod(start.month - 1 + i, 12)
        planned = date(start.year+y, m+1, start.day).isoformat()
        if planned > days[-1]:
            break
        result.append(next(d for d in days if d >= planned))
    assert len(result) == len(set(result)) and result[0] == days[0]
    return result


def read_prices():
    data = {INDEX: {r['date']:r for r in read(BASE / 'quotes/sh510300.csv')}}
    rows = read(HERE / 'quotes.csv')
    for code in FUNDS:
        data[code] = {r['date']:r for r in rows if r['ticker'] == code}
        assert set(data[code]) == {d for d in data[INDEX] if EARLY <= d <= END}
    assert len(rows) == 276 and all(D(r['volume']) > 0 for r in rows)
    return data


PRICES = read_prices()
DIVIDENDS = {(r['code'], r['ex']):D(r['cash']) for r in read(BASE / 'cash_dividends.csv')}
assert [(d, c) for (s, d), c in DIVIDENDS.items() if s == INDEX and YEAR <= d <= END] == [
    ('2026-01-19', D('0.123'))]


def replay(label, symbol, start, fill, weight, count, trigger='none', restart=False):
    days = cal(start)
    schedule = monthly(days)[:count]
    assert len(schedule) == count and start == days[0] and END == days[-1]
    tranche = D(weight) / 100 / count  # budget inclusive of commissions
    units, reserve, active_income, cash, peak, worst, max_weight = map(D, (0, 0, 0, 1, 1, 0, 0))
    active_deposits, sales, buys, journal = [], [], [], []
    pending, finished = '', False
    key = f'{label}_{symbol}_{start}_{fill}_{weight}_{count}_{trigger}_{int(restart)}'
    for d in days:
        row = PRICES[symbol][d]
        price, mark = D(row[fill]), D(row['close'])
        assert price > 0 and mark > 0
        # Dividends already earned are receivable on ex-date, always kept outside trading cash.
        inc = units * DIVIDENDS.get((symbol, d), D(0))
        reserve += inc
        active_income += inc
        if pending:
            assert pending < d and units > 0 and active_deposits
            proceeds = units * price
            cash += proceeds * (1 - FEE)
            sales.append(d)
            journal.append([key, d, pending, 'sell', price, units, proceeds * FEE])
            units, active_income = D(0), D(0)
            active_deposits = []
            pending, finished = '', not restart
        elif d in schedule and not finished:
            entry = tranche / (price * (1 + FEE))
            units += entry
            cash -= tranche
            active_deposits.append(d)
            buys.append(d)
            journal.append([key, d, '', 'buy', price, entry, entry * price * FEE])
        nav = cash + reserve + units * mark
        assert cash > D('-1e-25') and nav > 0
        peak = max(peak, nav)
        max_weight = max(max_weight, units * mark / nav)
        worst = max(worst, 1 - nav / peak)
        # The target applies to the active deposits, excluding unused cash and completed rounds.
        if trigger != 'none' and active_deposits and d > active_deposits[0]:
            if trigger == 'annual':
                threshold = sum(tranche * D('1.07') ** (D((date.fromisoformat(d) -
                    date.fromisoformat(b)).days)/365) for b in active_deposits)
            else:
                assert trigger == 'total'
                threshold = len(active_deposits) * tranche * D('1.07')
            if units * mark + active_income >= threshold:
                pending = d
    assert len(buys) <= count and len(sales) <= len(buys)
    summary = dict(id=key, model=label, symbol=symbol, start=start, end=END, days=len(days),
                   fill=fill, budget_pct=weight, scheduled=count, trigger=trigger, restart=int(restart),
                   bought=len(buys), sold=len(sales), first_sale=sales[0] if sales else '',
                   pending=pending, return_pct=f'{(nav-1)*100:.6f}', mdd_pct=f'{worst*100:.6f}',
                   max_close_weight_pct=f'{max_weight*100:.6f}')
    logs = [dict(id=i, date=d, trigger_close=t, side=s, price=p,
                 units=f'{u:.12f}', fee=f'{c:.12f}') for i,d,t,s,p,u,c in journal]
    return summary, logs


def run(check):
    stats, orders = [], []

    def add(*args):
        summary, fills = replay(*args)
        stats.append(summary)
        orders.extend(fills)
        return summary

    for phase in ('open', 'close'):
        for begin in (YEAR, HALF):
            n = len(monthly(cal(begin)))
            add('target', INDEX, begin, phase, 100, n)
            for rule in ('annual', 'total'):
                for reset in (False, True):
                    add('target', INDEX, begin, phase, 100, n, rule, reset)
            anchor = add('hold', INDEX, begin, phase, 100, 1)
            reference, = [r for r in read(BASE / 'audit_results.csv')
                           if r['account'] == 'CSI300_ETF' and r['price'] == phase
                           and r['start'] == begin and D(r['fee_bp']) == 5]
            for field in ('return_pct','mdd_pct'):
                assert abs(D(anchor[field])-D(reference[field])) < D('0.000001')
        for begin in (EARLY, HALF):
            for symbol in FUNDS + (INDEX,):
                for weight in (5, 10, 15):
                    for count in (1, 3, 6):
                        add('budget', symbol, begin, phase, weight, count)
    assert len({r['id'] for r in stats}) == len(stats) == 132
    assert len([r for r in stats if r['model'] == 'target']) == 20
    save('scenarios.csv', stats, check)
    save('orders.csv', orders, check)
    print(len(stats), '情景，', len(orders), '笔订单。开收盘沪深 300 参照复核通过。')


if __name__ == '__main__':
    run('--check' in sys.argv)
