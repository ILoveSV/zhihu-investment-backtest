"""Reproduce both rotation filters and attribute their difference, using repository data only."""
import argparse
import csv
import io
import math
import sys
from collections import Counter
from itertools import groupby
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SIGNALS = ROOT / 'signals'
sys.dont_write_bytecode = True
sys.path.insert(0, str(SIGNALS))
from replay import (ASSETS, BASE, YEAR, COMMON, END, cal, get_signals, quotes,
                    read, run, targets, validate)
from replay_model import prices, D, S

FEE = .0005
MODES = ('positive', 'above_ma')


def save(name, rows, check):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    data = stream.getvalue().encode('utf-8-sig')
    dest = HERE / name
    if check:
        assert dest.read_bytes() == data, 'Mismatch ' + name
    else:
        dest.write_bytes(data)
    print(name, len(rows))


def fmt(x):
    return f'{x or 0.:.8f}'


def signal_paths():
    q = read(SIGNALS/'closes.csv')
    validate(q)
    days = [r['date'] for r in q]
    def series(k):
        return {r['date']:float(r[k]) for r in q if r[k]}
    data = {'index':{ASSETS[0]:{k:float(v) for k,v in quotes('csi300_price_index').items()},
                     ASSETS[1]:series('sina')},
            'ETF':{a:series(a) for a in ASSETS}}
    archived = read(SIGNALS/'paths.csv')
    table = {}
    for source, book in data.items():
        rows = list(get_signals(days,book,YEAR,END))
        original = [r for r in archived if r['feed']==source]
        assert len(rows)==len(original)==242
        table[source] = []
        for r, old in zip(rows,original):
            assert all(str(v) == old[k] for k,v in r.items())
            i = days.index(r['signal'])
            trade = r['trade']
            assert r['signal'] == cal[cal.index(trade)-1]
            # Use the source closes directly to avoid rounding at zero or a tie.
            momentum = {a:book[a][days[i]]/book[a][days[i-20]]-1 for a in ASSETS}
            leader = max(ASSETS,key=momentum.get)
            ma = math.fsum(book[leader][d] for d in days[i-39:i+1])/40
            last = book[leader][days[i]]
            pos = leader if momentum[leader]>0 else ''
            assert r['above_ma'] == (leader if last > ma else '')
            cls = ('both' if r['above_ma'] else 'positive_only') if pos else (
                   'ma_only' if r['above_ma'] else 'cash')
            table[source].append(dict(feed=source,signal=r['signal'],trade=trade,
                                      leader=leader,roc20_pct=fmt(momentum[leader]*100),
                                      last=last,ma40=fmt(ma),above_ma_pct=fmt(100*(last/ma-1)),
                                      positive=pos,above_ma=r['above_ma'],state=cls))
    old = read(BASE/'fulai_style_signals.csv')
    half = [r for r in table['ETF'] if r['trade']>=COMMON]
    assert len(half)==len(old)==134
    for r,t in zip(half,old):
        assert r['trade']==t['trade_date'] and all(r[k]==t[k] for k in MODES)
    return table


def intervals(rows, fill, gross, key):
    """Account for price differences between consecutive trading instants, excluding fees."""
    # Neither account holds 510300 going into the dividend date. Reject nontrivial actions.
    for mode in MODES:
        prior = ''
        for r in rows:
            d = r['trade']
            if prior:
                assert prior not in S.get(d,{}) and all(code!=prior for code,_,_ in D[d])
            prior = r[mode]
    pos, ma = (1+gross[m]/100 for m in MODES)
    scale = (ma-pos)/(math.log(ma)-math.log(pos)) if ma != pos else ma
    out, capital = [], dict.fromkeys(MODES,1.)
    i = 0
    for pair, group in groupby(rows,key=lambda r:(r['positive'],r['above_ma'])):
        span = list(group)
        i += len(span)
        asset = pair[0] or pair[1]
        if not asset:
            continue
        assert not all(pair) or pair[0]==pair[1]
        first, last = span[0], span[-1]
        d0 = first['trade']
        d1 = rows[i]['trade'] if i<len(rows) else last['trade']
        phase = fill if i<len(rows) else 'close'
        p0, p1 = prices(asset,d0,fill), prices(asset,d1,phase)
        factor = p1/p0
        for mode in MODES:
            if first[mode]:
                capital[mode] *= factor
        sign = int(bool(pair[1]))-int(bool(pair[0]))
        contribution = scale * 100 * math.log(factor) * sign
        out.append(dict(**key,state=first['state'],ticker=asset,first_signal=first['signal'],
                        leader_roc20_pct=first['roc20_pct'],gap_to_ma40_pct=first['above_ma_pct'],
                        start_trade=d0,last_target=last['trade'],days=len(span),to_date=d1,
                        to_price_type=phase,from_price=p0,to_price=p1,
                        gross_move_pct=fmt(100*(factor-1)),ma_minus_positive_pp=fmt(contribution)))
    for mode in MODES:
        assert abs(100*(capital[mode]-1)-gross[mode])<1e-8
    assert abs(sum(float(r['ma_minus_positive_pp']) for r in out)-100*(ma-pos))<1e-6
    return out


def main(check):
    paths = signal_paths()
    old_ma = {(r['start'],r['end'],r['feed'],r['fill']):r for r in read(SIGNALS/'rotation.csv')
              if r['mode']=='above_ma'}
    old_etf = {(r['strategy'],r['fill']):r for r in read(BASE/'fulai_style_results.csv')}
    windows = [('year',YEAR,END),('common',COMMON,END)]
    windows += [('rolling',r['start'],r['end']) for r in read(BASE/'fulai_rolling.csv')
                if r['execution']=='open']
    windows += [('shift',cal[cal.index(COMMON)+offset],END) for offset in (-20,-10,10,20)]
    output, gaps, spells = [], [], []
    for kind,start,end in windows:
        seqs = {k:[r for r in seq if start<=r['trade']<=end] for k,seq in paths.items()}
        for feed,seq in seqs.items():
            assert [r['trade'] for r in seq] == cal[cal.index(start):cal.index(end)+1]
            count = Counter(r['state'] for r in seq)
            for fill in ('open','close'):
                key = dict(window=kind,start=start,end=end,feed=feed,fill=fill)
                returns, gross = {}, {}
                benchmark = run({seq[0]['signal']:dict.fromkeys(ASSETS,.5)},start,end,
                                fee=FEE,period=fill)['return_pct']
                for mode in MODES:
                    plan = targets(seq,mode)
                    res = run(plan,start,end,period=fill,fee=FEE)
                    raw = run(plan,start,end,period=fill,fee=0)
                    assert not res['blocked'] and not raw['blocked']
                    value = returns[mode] = res['return_pct']
                    gross[mode] = raw['return_pct']
                    if mode=='above_ma' and kind!='shift':
                        old = old_ma[start,end,feed,fill]
                        for k in ('return_pct','mdd_pct'):
                            assert abs(res[k]-float(old[k])) < .000001
                        assert abs(benchmark-float(old['hold_pct']))<.000001
                    if kind=='common' and feed=='ETF':
                        for k in ('return_pct','mdd_pct','trades','turnover_pct'):
                            assert abs(res[k]-float(old_etf[mode,fill][k]))<1e-8
                    diff = sum(a[mode]!=b[mode] for a,b in zip(seqs['index'],seqs['ETF']))
                    output.append(dict(**key,mode=mode,days=len(seq),invested_targets=sum(bool(r[mode]) for r in seq),
                                       feed_mismatches=diff,trade_days=res['trades'],
                                       turnover_pct=fmt(res['turnover_pct']),return_pct=fmt(value),
                                       mdd_pct=fmt(res['mdd_pct']),zero_fee_pct=fmt(gross[mode]),
                                       fee_drag_pp=fmt(gross[mode]-value),hold_pct=fmt(benchmark)))
                gap = returns['above_ma']-returns['positive']
                price = gross['above_ma']-gross['positive']
                pieces = intervals(seq,fill,gross,key)
                if kind in ('year','common'):
                    spells.extend(pieces)
                def group_total(label):
                    return sum(float(p['ma_minus_positive_pp']) for p in pieces if p['state']==label)
                gaps.append(dict(**key,both=count['both'],both_cash=count['cash'],
                                 positive_only=count['positive_only'],ma_only=count['ma_only'],
                                 positive_pct=fmt(returns['positive']),ma_pct=fmt(returns['above_ma']),
                                 gap_pp=fmt(gap),positive_only_pp=fmt(group_total('positive_only')),
                                 ma_only_pp=fmt(group_total('ma_only')),price_gap_pp=fmt(price),
                                 fee_gap_pp=fmt(gap-price)))
    assert len(output)==88 and len(gaps)==44 and len(old_ma)==28
    assert len([x for x in output if x['window']=='common' and x['mode']=='positive'
                and x['feed_mismatches']==0 and x['invested_targets']==40]) == 4
    extra = [r for r in spells if r['window']=='common' and r['feed']=='index'
             and r['fill']=='open' and r['state']=='positive_only']
    assert len(extra)==14 and sum(int(r['days']) for r in extra)==28
    assert sum(float(r['gross_move_pct'])<0 for r in extra)==13
    assert all(abs(float(g['gap_pp'])-float(g['price_gap_pp'])-float(g['fee_gap_pp']))<1e-6
               for g in gaps)
    save('filters.csv',output,check)
    save('gaps.csv',gaps,check)
    save('intervals.csv',spells,check)
    save('signals.csv',paths['index']+paths['ETF'],check)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true',help='Rebuild in memory and compare each table.')
    main(parser.parse_args().check)
