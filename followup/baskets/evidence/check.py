"""Offline checks. Add --pdf to compare 48 disclosure PDFs against their SHA-256."""
import csv
from decimal import Decimal
import hashlib
from pathlib import Path
import subprocess
import sys
from time import sleep

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
EARLY = {'sz159338', 'sh511090', 'sh511360', 'sh518880'}
LATE = {'sh511260', 'sh513500', 'sh515450', 'sz159201'}


def read(file):
    with file.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def check_source(url, digest):
    assert len(digest) == 64 and url.startswith('https://pdf.dfcfw.com/pdf/H2_AN')
    if '--pdf' in sys.argv:
        data = subprocess.check_output(['curl', '-fsSL', '--retry', '1', '--max-time', '20', url])
        assert data.startswith(b'%PDF') and hashlib.sha256(data).hexdigest() == digest, url
        sleep(.2)


def main():
    prices = read(HERE.parent/'prices.csv')
    days = [r['date'] for r in prices]
    assert days == sorted(set(days)) and days[-1] == '2026-12-25'
    regs = {(r['ticker'], r['ex']): r for r in read(HERE/'registrations.csv')}
    cash = {}
    for r in read(HERE/'dividends.csv'):
        ticker, ex, pay = r['ticker'], r['ex'], r['pay']
        key = ticker, ex
        assert key not in cash and ex < pay and pay in days
        assert regs[key]['record'] == days[days.index(ex)-1]
        check_source(r['source'], regs[key]['sha256'])
        cash[key] = Decimal(r['cash'])
    assert len(cash) == len(regs) == 13
    assert {t: sum(v for (s, _), v in cash.items() if t == s) for t, _ in cash} == {
        'sh511260': Decimal('7.4455'), 'sh515450': Decimal('.125'), 'sh511090': Decimal('3')}
    halts = read(HERE/'halts.csv')
    prior = [r for r in read(ROOT/'audit/halts.csv') if r['ticker'] == 'sh513500']
    assert len({r['date'] for r in halts}) == len(halts) == len(prior) == 35
    for r, old in zip(halts, prior):
        assert all(old[k] == v for k, v in r.items())
        assert r['phase'] == 'open' and r['date'] in days
        check_source(r['source'], old['sha256'])
    near = []
    for ticker in sorted(EARLY | LATE):
        start = '2024-11-04' if ticker in EARLY else '2025-06-30'
        for i, row in enumerate(prices):
            d = row['date']
            if d < start:
                continue
            for phase in ('open', 'close'):
                price = Decimal(row[ticker+'_'+phase])
                assert price > 0
                if i:
                    before = Decimal(prices[i-1][ticker+'_close'])-cash.get((ticker,d),0)
                    if abs(price/before-1) >= Decimal('.099'):
                        near.append((ticker, d, phase, price))
    assert near == [('sh518880', '2026-02-02', ph, Decimal('9.908')) for ph in ('open','close')]
    print('PASS 13 cash dividends, 35 open halts, 2 near-limit prices')


if __name__ == '__main__':
    main()
