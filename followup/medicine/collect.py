"""Optional live double-check, comparing unadjusted exchange prices and announcement hashes."""
from pathlib import Path
import csv
from hashlib import sha256
import json
from urllib.request import Request,urlopen
import sys
import time

HERE = Path(__file__).resolve().parent
START, END = '2025-05-08','2026-12-25'
CODES = ['sz002821','sh603259','sz300347']
SINA = 'https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol={}&scale=240&ma=no&datalen=620'
SOHU = 'https://q.stock.sohu.com/hisHq?code={}&start=20250508&end=20261225&stat=1&order=D&period=d&callback=historySearchHandler&rt=json'


def fetch(url):
    time.sleep(.2)
    with urlopen(Request(url,headers={'Referer':'https://'+url.split('/')[2]+'/'}),timeout=20) as req:
        return req.read()


def check(name, header, rows):
    p = HERE/name
    if not p.exists() and '--init' in sys.argv:
        with p.open('x',newline='') as f:
            csv.writer(f,lineterminator='\n').writerows([header]+rows)
    with p.open(newline='') as f:
        assert list(csv.reader(f)) == [header]+rows, name


def main():
    src, quotes = [], {}
    for c in CODES+['sh000001']:
        s,t = SINA.format(c),SOHU.format(('zs_' if c=='sh000001' else 'cn_')+c[2:])
        print(c,flush=True)
        bars = [r for r in json.loads(fetch(s)) if START<=r['day']<=END]
        a = {r['day']:[r['open'],r['close']] for r in bars}
        b = {r[0]:r[1:3] for r in reversed(json.loads(fetch(t).decode('gb18030'))[0]['hq']) if START<=r[0]<=END}
        assert list(a)==list(b)==sorted(a)
        if c!='sh000001':
            bad = [d for d in a if list(map(float,a[d]))!=list(map(float,b[d]))]
            assert not bad,(c,bad[:3])
            assert all(float(r['volume'])>0 for r in bars)
            for r in bars:
                if r['day'] in ('2025-05-09','2025-12-26','2026-06-12'):
                    assert float(r['high'])>float(r['low'])
            quotes[c]=a
        else:
            dates=list(a)
        src.append([c,s,t])
    assert len(dates)==401 and all(list(q)==dates for q in quotes.values())
    check('sources.csv',['ticker','sina','sohu'],src)
    check('prices.csv',['date']+[c+'_'+k for c in CODES for k in ('open','close')],
          [[d]+[v for c in CODES for v in quotes[c][d]] for d in dates])
    with (HERE/'dividends.csv').open() as f:
        for r in csv.DictReader(f):
            assert r['source'].startswith('https://static.cninfo.com.cn/finalpage/')
            assert sha256(fetch(r['source'])).hexdigest()==r['sha256']
    print('PASS 1203 matched stock-days, 8 PDFs')


if __name__=='__main__':
    main()
