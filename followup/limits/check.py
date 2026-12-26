"""Offline follow-up for Dot's 20:35 record. Run with --check to compare the stored CSVs."""
import argparse
import csv
import io
from datetime import date
from decimal import Decimal as D, getcontext
from functools import lru_cache
from pathlib import Path
from statistics import median

getcontext().prec = 36
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ALPHA = ROOT / 'top10' / 'alpha'
BASE = ROOT / 'baseline'
YEAR, EARLY, HALF, END = '2025-12-26', '2026-06-08', '2026-06-12', '2026-12-25'
ONE, ZERO, FEE, CAP = D(1), D(0), D('0.0005'), D('0.15')
SYMS = ('sh513050', 'sh513180')
IDX = 'sh510300'


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def save(name, rows, check):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    b = stream.getvalue().encode('utf-8-sig')
    dest = HERE / name
    if check:
        assert dest.read_bytes() == b, name + ' does not match'
    else:
        dest.write_bytes(b)
    print(name, len(rows))


def load_quotes():
    q = {s: {} for s in SYMS + (IDX,)}
    for r in read(ALPHA / 'quotes.csv') + read(BASE / 'quotes/sh510300.csv'):
        s, d = r.get('ticker', IDX), r['date']
        assert d not in q[s] and D(r['volume']) > 0
        q[s][d] = {k: D(r[k]) for k in ('open', 'close')}
    for sym in SYMS:
        assert set(q[sym]) == {d for d in q[IDX] if EARLY <= d <= END}
    return q


Q = load_quotes()
PRIOR = {r['id']: r for r in read(ALPHA / 'scenarios.csv')}
DIV = {r['ex']: D(r['cash']) for r in read(BASE / 'cash_dividends.csv')
       if r['code'] == IDX and YEAR <= r['ex'] <= END}
assert DIV == {'2026-01-19': D('0.123')}


def pct(v):
    return f'{100*v:.6f}'


def bp(v):
    return f'{10000*v:.6f}'


@lru_cache(None)
def days(start):
    ds = sorted(d for d in Q[IDX] if start <= d <= END)
    assert ds[0] == start and ds[-1] == END and len(ds) == {EARLY:138, HALF:134, YEAR:242}[start]
    return ds


def plan(start, day, n):
    # First buy on the study start. Later buys on a designated day in successive months.
    origin = date.fromisoformat(start)
    planned = [start]
    for i in range(1, n):
        carry, m = divmod(origin.month-1+i, 12)
        when = date(origin.year+carry, m+1, day).isoformat()
        planned.append(next(d for d in days(start) if d >= when))
    assert len(set(planned)) == n
    return planned


def sale_size(units, cash, mark, target):
    """Commit share quantity at prior close, including proportional sale fee in target equity."""
    value = units * mark
    nav = cash + value
    if target is None or value <= CAP * nav:
        return ZERO
    sold_value = (value - target * nav) / (ONE - target * FEE)
    assert ZERO < sold_value <= value
    assert abs((value - sold_value) / (nav - sold_value * FEE) - target) < D('1e-28')
    return sold_value / mark


def budget(symbol, start, phase, budget_pct, n, mode):
    plan_days = plan(start, int(start[-2:]), n)
    tranche = D(budget_pct) / 100 / n
    target = {'hold': None, 'trim15': CAP, 'trim14.5': D('0.145')}[mode]
    nav = peak = cash = ONE
    worst = units = planned_sale = max_w = sold = excess = fees = ZERO
    breaches = sells = below = buys = 0
    first = prev = ''
    events = []
    key = f'{symbol}_{start}_{phase}_{budget_pct}_{n}_{mode}'
    for d in days(start):
        fill, close = Q[symbol][d][phase], Q[symbol][d]['close']
        sale, planned_sale = planned_sale, ZERO
        buy = ZERO
        before = units * fill / (units * fill + cash)
        if sale:
            # Neither a favourable nor an adverse gap cancels an already scheduled order.
            assert ZERO < sale <= units and d not in plan_days and prev
            sold += sale * fill
            fees += sale * fill * FEE
            cash += sale * fill * (ONE - FEE)
            units -= sale
            sells += 1
            below += int(before <= CAP)
        elif d in plan_days:
            buy = tranche / ((ONE + FEE)*fill)
            units += buy
            cash -= tranche
            buys += 1
        assert cash >= ZERO and units >= ZERO
        nav = cash + units * close
        peak = max(peak, nav)
        worst = max(worst, ONE - nav / peak)
        w = units * close / nav
        max_w = max(max_w, w)
        if w > CAP:
            breaches += 1
            excess += w - CAP
            first = first or d
        planned_sale = sale_size(units, cash, close, target)
        if buy or sale or w > CAP:
            events.append(dict(case=key, date=d, prior_signal=prev if sale else '',
                               buy_units=f'{buy:.12f}', sold_units=f'{sale:.12f}', price=fill,
                               sale_cost_bp=bp(sale*fill*FEE), pretrade_weight_pct=pct(before),
                               close=close, cash=f'{cash:.12f}', units=f'{units:.12f}',
                               nav=f'{nav:.12f}', close_weight_pct=pct(w),
                               excess_pp=pct(max(ZERO, w-CAP)), next_sell_units=f'{planned_sale:.12f}'))
        prev = d
    assert buys == n and abs(fees-sold*FEE) < D('1e-26')
    assert not planned_sale  # no unfilled final signal in this snapshot
    if mode != 'hold':
        assert sells == breaches
    if budget_pct == '10':
        assert not breaches and not sells
    result = dict(case=key, ticker=symbol, start=start, fill=phase, budget_pct=budget_pct,
                  tranches=n, rule=mode, first_over=first, over_days=breaches,
                  max_weight_pct=pct(max_w), max_excess_pp=pct(max(ZERO, max_w-CAP)),
                  excess_pp_days=pct(excess), sells=sells, at_or_below_cap_before_sale=below,
                  sold_pct=pct(sold), sell_fee_bp=bp(fees), return_pct=pct(nav-ONE), mdd_pct=pct(worst))
    if mode == 'hold' and budget_pct != '14.5':
        ref = PRIOR[f'budget_{symbol}_{start}_{phase}_{budget_pct}_{n}_none_0']
        assert [result['return_pct'], result['mdd_pct'], result['max_weight_pct']] == [
            ref['return_pct'], ref['mdd_pct'], ref['max_close_weight_pct']]
    return result, events, nav, fees, worst


def limits(check):
    output, ledger = [], []
    for symbol in SYMS:
        for start in (HALF, EARLY):
            for phase in ('open', 'close'):
                for n in (3, 1, 6):
                    for amount in ('10', '14.5', '15'):
                        for mode in ('hold', 'trim15', 'trim14.5'):
                            result, events, nav, fees, dd = budget(symbol, start, phase, amount, n, mode)
                            if mode == 'hold':
                                ref, ref_dd = nav, dd
                            result.update(net_delta_bp=bp(nav-ref), price_effect_bp=bp(nav-ref+fees),
                                          mdd_delta_pp=pct(dd-ref_dd))
                            if not fees:
                                assert ref == nav
                            output.append(result)
                            ledger.extend(events)
    assert len(output) == 216 and len(set(x['case'] for x in output)) == 216
    save('limits.csv', output, check)
    save('limit_events.csv', ledger, check)


@lru_cache(None)
def growth(d, t):
    elapsed = (date.fromisoformat(d) - date.fromisoformat(t)).days
    assert elapsed >= 0
    return D('1.07') ** (D(elapsed)/365)


def goal(start, phase, day, n, threshold, restart, net_signal):
    schedule = plan(start, day, n)
    tranche = ONE/n
    nav = peak = cash = ONE
    units = dividends = income = worst = ZERO
    deposits, sold, log = [], [], []
    pending = ''
    finished = False
    buys = 0
    method = 'net' if net_signal else 'gross'
    key = f'{start}_{phase}_{day}_{n}_{threshold}_{int(restart)}_{method}'
    refs = (day == int(start[-2:]) or day == 1)
    for d in days(start):
        fill, close = Q[IDX][d][phase], Q[IDX][d]['close']
        inc = units * DIV.get(d, ZERO)
        dividends += inc
        income += inc
        signal, trade = '', ''
        if pending:
            assert pending < d and units > 0
            cash += units * fill * (1-FEE)
            sold.append(d)
            units = income = ZERO
            deposits = []
            finished = not restart
            signal, pending, trade = pending, '', 'sell'
        elif d in schedule and not finished:
            units += tranche / (fill*(1+FEE))
            cash -= tranche
            buys += 1
            deposits.append(d)
            trade = 'buy'
        assert cash >= -D('1e-25')
        nav = cash + units*close + dividends
        peak = max(peak, nav)
        worst = max(worst, ONE-nav/peak)
        active = units * close * (1-FEE if net_signal else ONE) + income
        limit = None
        if threshold != 'none' and deposits and deposits[0] < d:
            if threshold == 'annual':
                limit = tranche * sum(growth(d, t) for t in deposits)
            else:
                assert threshold == 'total'
                limit = tranche * len(deposits) * D('1.07')
            if active >= limit:
                pending = d
        if refs and (trade or pending or d == '2025-12-30'):
            log.append(dict(case=key, date=d, side=trade, signal=signal, price=fill if trade else '',
                            shares_after=f'{units:.12f}', close=close, account_nav=f'{nav:.12f}',
                            active_value=f'{active:.12f}', threshold=f'{limit:.12f}' if limit else '',
                            sell_next_day=int(bool(pending))))
    assert len(sold) <= buys <= n
    return dict(case=key, start=start, fill=phase, day=day, scheduled=n, trigger=threshold,
                restart=int(restart), test=method, buys=buys, sells=len(sold),
                first_sale=sold[0] if sold else '', pending=pending, paid_pct=pct(buys*tranche),
                return_pct=pct(nav-ONE), mdd_pct=pct(worst)), log


def calendars(check):
    output, logs, groups = [], [], {}
    for start, n in ((YEAR,12),(HALF,7)):
        # Equal-frequency day grid. Two extra annual schedules reconcile the prior records.
        pairs = [(d,n) for d in range(1,26)]
        if start == YEAR:
            pairs += [(26,12),(1,13)]
        for phase in ('open','close'):
            for day,count in pairs:
                params = [('none', False, False)] + [(t, r, f) for t in ('annual', 'total')
                          for r in (False, True) for f in (False, True)]
                for trigger, restart, net in params:
                    row, log = goal(start, phase, day, count, trigger, restart, net)
                    if day == int(start[-2:]) and not net:
                        key = f'target_{IDX}_{start}_{phase}_100_{count}_{trigger}_{int(restart)}'
                        assert all(row[k] == PRIOR[key][k] for k in ['return_pct','mdd_pct','first_sale'])
                    if day <= 25 and count == n:
                        group = (start,phase,trigger,int(restart),row['test'])
                        groups.setdefault(group, []).append(row)
                    output.append(row)
                    logs.extend(log)
    ranges = []
    for key, rows in groups.items():
        assert len(rows) == 25 and {r['day'] for r in rows} == set(range(1,26))
        start, phase, trigger, restart, test = key
        values = [D(r['return_pct']) for r in rows]
        ranges.append(dict(start=start, fill=phase, trigger=trigger, restart=restart, test=test,
                           schedules=len(rows), positive=sum(x>0 for x in values),
                           any_sale=sum(r['sells']>0 for r in rows),
                           min_pct=min(values), median_pct=median(values), max_pct=max(values),
                           max_mdd_pct=max(D(r['mdd_pct']) for r in rows)))
    assert len(output) == 936 and len(ranges) == 36
    save('calendars.csv', output, check)
    save('calendar_ranges.csv', ranges, check)
    save('calendar_events.csv', logs, check)


def verify():
    # An opening gap after a signal must not change the quantity already committed.
    params = ('sh513180', HALF, 'open', '15', 3, 'trim15')
    before, events, *_ = budget(*params)
    assert (before['over_days'], before['sells'], before['at_or_below_cap_before_sale']) == (3, 3, 2)
    def order(rows):
        signal = next(e for e in rows if e['date'] == '2026-08-12')
        fill = next(e for e in rows if e['date'] == '2026-08-13')
        assert fill['prior_signal'] == signal['date']
        assert D(fill['sold_units']) > 0 and fill['sold_units'] == signal['next_sell_units']
        return fill['sold_units']
    next_day = Q['sh513180']['2026-08-13']
    original = next_day['open']
    try:
        next_day['open'] = original * D('0.95')
        assert order(events) == order(budget(*params)[1])
    finally:
        next_day['open'] = original
    for rule, net, dt, ret in [('none',False,'','-13.45'), ('total',False,'2026-05-14','3.49'),
                               ('annual',True,'2026-01-06','0.23'), ('annual',False,'2025-12-31','0.01')]:
        row, _ = goal(YEAR, 'open', 1, 13, rule, False, net)
        assert row['first_sale'] == dt and round(D(row['return_pct']), 2) == D(ret)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Read-only comparison against saved files')
    compare = parser.parse_args().check
    verify()
    limits(compare)
    calendars(compare)
