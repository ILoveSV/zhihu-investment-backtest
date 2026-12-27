"""Check the frozen core portfolio evidence offline. --pdf also verifies disclosure hashes."""
from collections import Counter
import csv
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
DAYS = set('2022-04-07 2024-07-10 2025-02-28 2025-07-25 2025-12-26 2026-06-12 '
           '2026-08-20 2026-08-25 2026-08-26'.split())


def load(p):
    with (HERE/p).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def check():
    quotes = load('../prices.csv')
    i = {r['date']:n for n,r in enumerate(quotes)}
    assert DAYS <= i.keys()
    sources = [s for s in load('../sources.csv') if s['ticker'] != 'sh000001']
    assert len(sources) == 7 and not load('dividends.csv')
    for s in sources:
        t = s['ticker']
        for d in DAYS:
            if d <= s['start']:
                continue
            prev = Decimal(quotes[i[d]-1][t+'_close'])
            for k in ['_open','_close']:
                assert abs(Decimal(quotes[i[d]][t+k])/prev-1)<Decimal('.099'), (t,d,k)
    halts, docs = load('halts.csv'), load('pdfs.csv')
    def key(r):
        return (r['date'],r['ticker'],r['phase'])
    selected = {key(r) for r in halts}
    assert len(halts) == len(selected) == 154 and len(docs) == 161
    assert selected == {key(r) for r in docs}
    assert {key(r) for r in halts if r['date'] in DAYS} == {
        ('2026-08-20','sh513100','open'),('2026-08-26','sh513100','open')}
    assert Counter((t,p) for d,t,p in selected) == {
        ('sh513100','open'):111, ('sh513100','close'):7, ('sh513500','open'):36}
    refs = {r['source']:key(r) for r in docs}
    assert len(refs)==len(docs)
    for r in halts:
        assert r['date'] in i and refs[r['source']]==key(r)
    for r in docs:
        assert r['source'].startswith('https://pdf.dfcfw.com/pdf/H2_AN') and len(r['sha256'])==64
        if '--pdf' in sys.argv:
            data = subprocess.check_output(['curl','-fsSL','--retry','1','--max-time','20',r['source']])
            assert data.startswith(b'%PDF') and sha256(data).hexdigest()==r['sha256'],r['source']
            time.sleep(.2)
    print('PASS 161 references, 154 halt windows, 2 affected opens across 9 test dates')


if __name__=='__main__':
    check()
