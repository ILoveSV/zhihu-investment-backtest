"""Offline audit of the 237 white-signals observations at Dot f0ccc3f3."""
import argparse
import csv
import io
import hashlib
import os
import re
import sys
from collections import Counter
from functools import lru_cache
from itertools import permutations
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = ROOT / 'baseline'
DOT = ROOT / 'dot记录' / '知乎投资研究_逐帖正文.md'
SNAPSHOT = HERE / 'signals_f0ccc3f3.csv'
YEAR, HALF, END = '2025-12-26', '2026-06-12', '2026-12-25'
NEW = ('2026-11-30', '2026-12-01', '2026-12-02', '2026-12-03')

# The archived model loads inputs relative to its directory at import time.
sys.dont_write_bytecode = True
sys.path.insert(0, str(BASE))
cwd = Path.cwd()
try:
    os.chdir(BASE)
    import replay_model as replay
finally:
    os.chdir(cwd)
    sys.path.pop(0)
CODE = {code[2:]: k for k, code in replay.W.items()}
NEXT = {d: t for d, t in zip(replay.cal, replay.cal[1:]) if t <= END}


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def save(path, rows, check):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    b = stream.getvalue().encode('utf-8-sig')
    if check:
        assert path.read_bytes() == b, path.name + ' differs from expected snapshot'
    else:
        path.write_bytes(b)
    print(path.name, len(rows))


def tag(text):
    if text in {'-', '未能确认'}:
        return '-' if text == '-' else '?'
    decoded = {}
    for pair in text.split('；'):
        match = re.fullmatch(r'(\d{6}) (\d{1,3})%', pair)
        assert match, pair
        code, pct = match.groups()
        assert CODE[code] not in decoded and 0 < int(pct) <= 100
        decoded[CODE[code]] = int(pct)
    assert 0 < sum(decoded.values()) <= 100
    return ' '.join(k+str(v) for k,v in decoded.items())


def parse_dot(path):
    block = path.read_text(encoding='utf-8-sig').split('\n## 宜昌白云飞\n')[1].split('\n## ')[0]
    rows = []
    for line in block.splitlines():
        if not line.startswith('|') or ('帖子时间' in line or line.startswith('|---')):
            continue
        label, text, state = [v.strip() for v in line.strip('|').split('|')]
        m = re.fullmatch(r'\[(.+)\]\((https://zhuanlan\.zhihu\.com/p/\d+)\)', label)
        when, url = m.groups() if m else (label, '')
        dt, clock = when.split()
        assert re.fullmatch(r'\d{4}-\d{2}-\d{2}', dt) and re.fullmatch(r'时间未记|\d\d:\d\d', clock)
        assert bool(url) == ('底稿无原帖编号' not in state)
        rows.append(dict(date=dt, time='' if clock=='时间未记' else clock, url=url,
                         positions=text, dot_state=state))
    return rows


def reconcile(rows):
    base = read(BASE / 'white_signals.csv')
    assert len(base) == len(rows) == len(set(r['date'] for r in rows)) == 237
    assert sum(bool(r['url']) for r in rows) == len({r['url'] for r in rows if r['url']}) == 217
    result = []
    for b, r in zip(base, rows):
        dt, text, state = r['date'], r['positions'], r['dot_state']
        new_id = r['url'].rsplit('/',1)[-1]
        added = dt in NEW
        assert dt == b['date'] and dt in replay.cal
        assert tag(text) == b['tag'], (dt,text,b)
        expected = {'-':'见底稿标签', '?':'底稿缺失，不视为空仓'}.get(b['tag'], b['state'] or '仓位编码可解')
        if not new_id:
            expected += '；底稿无原帖编号，未能逐帖溯源'
        assert state == expected, (dt, state, b)
        if added:
            assert not b['article_id'] and not b['time'] and new_id and r['time'] > '15:00'
        else:
            assert (new_id,r['time']) == (b['article_id'],b['time']), (dt,r,b)
        result.append(dict(**r, old_id=b['article_id'], old_time=b['time'], tag=b['tag'],
                           link_change='added' if added else ('existing' if new_id else 'missing'),
                           next_session=NEXT.get(dt,'')))
    assert Counter(x['link_change'] for x in result) == {'existing':213,'added':4,'missing':20}
    return result


def fmt(n):
    return f'{n:.8f}'


def analyze(rows, check):
    reference = {(r['start'],r['price']):r for r in read(BASE/'audit_results.csv')
                 if r['account']=='white' and float(r['fee_bp'])==5}
    old = frozenset(r['date'] for r in rows if not r['old_id'])
    missing = frozenset(r['date'] for r in rows if not r['url'])
    assert old - missing == set(NEW) and len(old) == 24
    byday = {r['date']:r for r in rows}
    all_rows, single, combinations, attribution = [], [], [], []
    expected = {(YEAR,'open'):(-2.68,1.34,4.58), (YEAR,'close'):(-31.15,-24.49,-20.48),
                (HALF,'open'):(-13.62,-10.05,-7.17), (HALF,'close'):(-28.79,-21.90,-17.75)}
    for (start, phase), anchors in expected.items():
        sessions = {d for d,t in NEXT.items() if start <= t <= END}
        absent = sessions - byday.keys()
        active = {d: {replay.W[k]:int(v)/100 for k,v in re.findall(r'([A-Q])(\d+)',r['tag'])}
                  for d,r in byday.items() if d in sessions and r['tag'] != '?'}
        assert (len(sessions),len(absent),len(active)) == ((242,6,235) if start==YEAR else (134,3,130))
        assert sessions - absent - active.keys() == {'2026-07-30'} and old <= active.keys()
        assert not set().union(*active.values()).intersection(r['ticker'] for r in read(ROOT/'audit/halts.csv'))
        @lru_cache(None)
        def run(skip, fee=.0005):
            targets = {d:t for d,t in active.items() if d not in skip}
            result = replay.run(targets,start,END,period=phase,fee=fee)
            assert not result['blocked']
            return result

        def ret(skip):
            return run(skip)['return_pct']

        base = run(frozenset())
        ref = reference[start,phase]
        for k in ('return_pct', 'mdd_pct','trades','turnover_pct'):
            assert abs(base[k] - float(ref[k])) < 1e-8
        for (name,skip), anchor in zip([('all',frozenset()),('links_20h15',old),('links_21h20',missing)],anchors):
            res = run(skip)
            value, gross = ret(skip), run(skip,0)['return_pct']
            assert round(value,2) == anchor
            all_rows.append(dict(start=start, fill=phase, scenario=name, days=len(sessions),
                                 no_row=' '.join(sorted(absent)), unknown=1, excluded=len(skip),
                                 targets=len(active)-len(skip), trades_days=res['trades'],
                                 turnover_pct=fmt(res['turnover_pct']), return_pct=fmt(value),
                                 delta_vs_all_pp=fmt(value-base['return_pct']), mdd_pct=fmt(res['mdd_pct']),
                                 zero_fee_return_pct=fmt(gross), fee_drag_pp=fmt(gross-value)))
        for dt in sorted(old):
            entry = byday[dt]
            omit = ret(frozenset({dt}))
            restore = ret(old-{dt})
            single.append(dict(start=start,fill=phase,signal=dt,execute=NEXT[dt],target=entry['positions'],
                               status=entry['link_change'],omit_from_all_pct=fmt(omit),
                               omit_delta_pp=fmt(omit-base['return_pct']),
                               add_to_20h15_pct=fmt(restore),add_to_20h15_delta_pp=fmt(restore-ret(old)),
                               add_to_21h20_pct=fmt(ret(missing-{dt})) if dt in missing else '',
                               add_to_21h20_delta_pp=fmt(ret(missing-{dt})-ret(missing)) if dt in missing else ''))
        # The 4 added citations can enter a portfolio in 24 orders. Every subset is valued.
        for mask in range(16):
            adds = [dt for i,dt in enumerate(NEW) if (mask>>i)&1]
            v = ret(old-set(adds))
            combinations.append(dict(start=start,fill=phase,add_count=len(adds),added=' '.join(adds),
                                     return_pct=fmt(v),delta_vs_20h15_pp=fmt(v-ret(old))))
        changes = {d:[] for d in NEW}
        for order in permutations(NEW):
            skip = old
            for d in order:
                changes[d].append(ret(skip-{d})-ret(skip))
                skip = skip-{d}
            assert skip == missing
        assert abs(sum(sum(v)/24 for v in changes.values()) - (ret(missing)-ret(old))) < 1e-8
        for dt, v in changes.items():
            attribution.append(dict(start=start,fill=phase,signal=dt,execute=NEXT[dt],url=byday[dt]['url'],
                                    add_first_pp=fmt(ret(old-{dt})-ret(old)),
                                    add_last_pp=fmt(ret(missing)-ret(missing|{dt})),
                                    min_pp=fmt(min(v)),mean_pp=fmt(sum(v)/24),max_pp=fmt(max(v))))
    for path, records in [('scenarios.csv',all_rows),('single.csv',single),
                          ('four_cases.csv',combinations),('four_effects.csv',attribution)]:
        save(HERE/path,records,check)


def order_effect(check):
    # Isolate one inter-fill interval before the next portfolio target is applied.
    out = []
    for start in (YEAR,HALF):
        for phase in ('open','close'):
            orders = read(BASE/f'white_{start}_{phase}_orders.csv')
            interval = [r for r in orders if r['signal_bucket']=='2026-11-23']
            assert len(interval)==4 and {r['date'] for r in interval}=={'2026-11-24'}
            assert any(r['signal_bucket']=='2026-11-24' and r['date']=='2026-11-25' for r in orders)
            for r in sorted(interval,key=lambda r:r['ticker']):
                sym = r['ticker']
                assert all(sym not in replay.S.get(d,{}) and not any(c==sym for c,_,_ in replay.D[d])
                           for d in ('2026-11-24','2026-11-25'))
                p0, p1 = (replay.prices(sym,'2026-11-'+suffix,phase) for suffix in ('24','25'))
                assert float(r['price'])==p0
                exposure = float(r['gross'])*(1 if r['side']=='buy' else -1)
                effect = exposure*(p1/p0-1)-float(r['cost'])
                out.append(dict(start=start,fill=phase,ticker=sym,side=r['side'],trade_price_1124=p0,
                                next_price_1125=p1,price_change_pct=fmt(100*(p1/p0-1)),
                                signed_gross_pct=fmt(100*exposure),cost_bp=fmt(float(r['cost'])*10000),
                                executed_minus_skipped_pp=fmt(effect*100)))
    save(HERE/'nov23.csv',out,check)



def cross_platform(snapshot):
    """Check transcribed exposures only. Keep external publication times separate."""
    by_date = {r['date']:r for r in snapshot}
    cross = read(HERE/'cross_platform.csv')
    assert len({r['日期'] for r in cross}) == len(cross) == 5
    names = {'科创50':'A', '创业板':'B', '创业板50':'C', '创成长':'D',
             '中证500':'E', '中证1000':'F', '沪深300':'G', '上证50':'H', '科创创业':'I'}
    for row in cross:
        day = row['日期']
        src = by_date[day]
        assert row['出处'].startswith('https://caifuhao.eastmoney.com/news/'+day.replace('-', ''))
        assert row['财富号显示时间'] > '15:00' and src['next_session'] > day
        assert row['原快照状态'] == src['link_change']
        parts = [chunk.split() for chunk in row['持仓披露'].split(' / ')]
        assert sum(int(weight.rstrip('%')) for _,weight in parts) == int(row['仓位合计_pct'])
        codes = ' '.join(names[label]+weight.rstrip('%') for label,weight in parts)
        assert codes == row['对应底稿编码'] == src['tag']
    assert [r['日期'] for r in cross if r['原快照状态']=='missing'] == ['2026-11-12']
    print('5 cross-platform weights matched, 1 missing Zhihu link corroborated externally')


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true',help='Verify stored results without writing.')
    parser.add_argument('--source',type=Path,nargs='?',const=DOT,help='Compare snapshot against Dot Markdown.')
    parser.add_argument('--old-source',type=Path,help='Compare an optional earlier 24-gap Markdown table.')
    args = parser.parse_args()
    assert hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest() == (
        'f24752cd6d25443575a0d44fc6cc40e78b3e3afd2b7ee636ec9b0a6f8229bc4d')
    snapshot = read(SNAPSHOT)
    cross_platform(snapshot)
    fields = [{k:r[k] for k in ('date','time','url','positions','dot_state')} for r in snapshot]
    assert reconcile(fields) == snapshot
    if args.source:
        assert parse_dot(args.source) == fields, 'Dot table changed since f0ccc3f3'
        print('Dot Markdown verified, 237 rows')
    if args.old_source:
        prior = [dict(r) for r in fields]
        for r in prior:
            if r['date'] in NEW:
                r['time'] = r['url'] = ''
                r['dot_state'] += '；底稿无原帖编号，未能逐帖溯源'
        assert parse_dot(args.old_source) == prior
        print('Earlier Dot Markdown verified, 4 newly linked rows')
    analyze(snapshot,args.check)
    order_effect(args.check)
