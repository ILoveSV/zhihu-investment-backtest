"""Audit the frozen cash amounts and eligibility dates. --pdf rechecks CNINFO SHA-256."""
from collections import Counter, defaultdict
import csv
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent


def read(name):
    with (HERE/name).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def check():
    dates = [r['date'] for r in read('../prices.csv')]
    assert dates == sorted(set(dates)) and dates[-1] == '2026-12-25'
    source = {(r['ticker'], r['ex']):r for r in read('registrations.csv')}
    divs = read('dividends.csv')
    assert len(divs) == len(source) == len({(r['ticker'],r['ex']) for r in divs}) == 26
    total = defaultdict(D)
    for r in divs:
        t, ex, cash = r['ticker'], r['ex'], D(r['cash'])
        reg = source[t, ex]
        assert reg['record'] == dates[dates.index(ex)-1] and r['pay'] == ex
        assert reg['cninfo_date'] <= reg['record']
        assert D(reg['eastmoney_per10']) == cash*10
        assert abs(cash*10-D(reg['sina_per10'])) <= D('.00005')
        total[t] += cash
        assert r['source'].startswith('https://static.cninfo.com.cn/finalpage/'+reg['cninfo_date']+'/')
        if '--pdf' in sys.argv:
            data = subprocess.check_output(['curl','-fsSL','--retry','1','--max-time','20',r['source']])
            assert data.startswith(b'%PDF') and sha256(data).hexdigest() == reg['pdf_sha256'],r['source']
            time.sleep(.15)
    assert total == {'sh600585':D('8.63'),'sz000333':D('17.101479'),'sh601318':D('5.30'),
                     'sz000858':D('8.3266852'),'sh601225':D('1.006')}
    held = [r for r in divs if r['ticker']!='sh600585' or r['ex']<'2025-05-09']
    assert Counter(r['ticker'] for r in held) == {
        'sh600585':4, 'sz000333':8, 'sh601318':4, 'sz000858':3, 'sh601225':3}
    print('PASS 26 cash events, 22 while following all four allocation cards')


if __name__ == '__main__':
    check()
