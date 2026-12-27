"""Test differences on a common price and execution basis. Never overwrite archived signals."""
import re
import replay as m


def show(p):
    if p is None:
        return 'unavailable'
    return ' '.join(f'{c}={w*100:.4f}%' for c,w in sorted(p.items())) or 'cash'


def main():
    alpha = 'ABCDEFGHIJKLMNOPQ'
    codes = '588000 159915 159949 159967 510500 512100 510300 510050 159781 159901 588200 518880 159981 563300 162411 164824 159985'.split()
    symbols = dict(zip(alpha,codes))
    posts = {r['date']:r for r in m.read('../../baseline/white_signals.csv')}
    first,half,end = '2025-12-26','2026-06-12','2026-12-25'
    ledger = dict(m.targets)
    window = [d for d in m.dates if m.prior[first] <= d < m.END]
    gaps,disagree = [],[]
    mapped, compare = {},[]
    for d in m.assets:
        if not m.prior[first]<=d<end:
            continue
        t = posts.get(d,{}).get('tag','?')
        mapped[d] = None if t=='?' else {symbols[k]:int(v)/100 for k,v in re.findall(r'([A-Q])(\d+)',t)}
        if d in window:
            note='same_names'
            if t=='?':
                gaps.append(d)
                note='missing' if d not in posts else 'unclear'
            elif set(mapped[d])!=set(ledger[d]):
                disagree.append(d)
                note='different_names'
            compare.append([d,posts.get(d,{}).get('article_id',''),note,show(mapped[d]),show(ledger[d])])
    assert gaps==['2026-01-22','2026-01-26','2026-06-05','2026-07-30']
    assert disagree==['2026-04-08','2026-04-09'] and len(compare)==148
    m.save('comparison.csv','date article classification archive ledger',compare)
    # Extend pricing past the last uninterrupted ledger date only for article-based cases.
    extra = [d for d in m.assets if m.END < d <=end]
    count=0
    for c in codes:
        for r in m.read('../../baseline/quotes/'+('sz' if c.startswith('1') else 'sh')+c+'.csv'):
            dt=r['date']
            q=tuple(float(r[k]) for k in ('open','high','low','close','volume'))
            if dt in m.dates:
                assert m.bars[dt][c][:4]==q[:4]
                count+=1
            elif dt in extra:
                m.bars.setdefault(dt,{})[c]=q
    assert count==2839 and all(len(m.bars[d])==len(codes) for d in extra)
    m.dates.extend(extra)
    for r in m.read('../../baseline/cash_dividends.csv'):
        if r['ex'] in extra and r['code'][2:] in codes:
            m.div[r['ex'],r['code'][2:]]=float(r['cash']),r['pay']
    assert not any(r['date'] in extra and r['code'][2:] in codes for r in m.read('../../baseline/splits.csv'))
    assert not any(r['date'] in extra and r['ticker'][2:] in codes for r in m.read('../../audit/halts.csv'))
    halts = m.halt.copy()
    rows=[]
    for start,stop in [(first,m.END),(first,end),(half,end)]:
        for phase in ('open','close'):
            ref=next(float(r['nav']) for r in m.read(f'../../baseline/white_{start}_{phase}_nav.csv') if r['date']==stop)
            cases=[('as_archived',[]),('adjust_halt',[])]
            if start==first:
                cases += [(v,[v]) for v in gaps+disagree]
                cases += [('four_gaps',gaps),('two_conflicts',disagree),('all_six',gaps+disagree)]
            else:
                cases.append((gaps[-1],[gaps[-1]]))
            if stop==m.END:
                cases.append(('ledger_weights',window))
            for name,replacements in cases:
                m.targets.update(mapped)
                m.targets.update({day:ledger[day] for day in replacements})
                m.halt = set() if name=='as_archived' else halts
                result,_,blocked=m.run(start,stop,phase)
                value=result[0]
                if name=='as_archived':
                    assert abs(value-(ref-1)*100)<1e-6
                if name=='adjust_halt':
                    base=value
                rows.append([start,stop,phase,name,value,result[1],len(blocked),value-(ref-1)*100,
                             '' if name=='as_archived' else value-base])
    m.save('sensitivity.csv','first last phase scenario return_pct mdd_pct blocked change_vs_archive_pp change_vs_halt_pp',rows)
    print('PASS 2,839 shared daily bars, 148 ledger pairs, 6 archived NAVs,',len(rows),'cases')


if __name__=='__main__':
    main()
