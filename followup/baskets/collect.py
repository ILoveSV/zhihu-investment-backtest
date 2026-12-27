"""Fetch raw ETF bars from Sina and Tencent, compare both and the original frozen files."""
import csv
import json
from pathlib import Path
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CODES = 'sh511090 sh511260 sh511360 sh513500 sh515450 sh518880 sz159201 sz159338'.split()
START, END = '2024-11-04','2026-12-25'
CACHE = ROOT/'.cache/basketdata'
SINA = 'https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol={}&scale=240&ma=no&datalen=680'
QQ = 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={},day,2024-11-01,2026-12-25,620,'


def fetch(vendor, ticker, url):
    p = CACHE/(vendor+ticker+'.json')
    if not p.exists():
        req = Request(url,headers={'Referer':'https://'+url.split('/')[2]+'/'})
        with urlopen(req,timeout=25) as f:
            data = f.read()
        json.loads(data)
        p.write_bytes(data)
    return json.loads(p.read_bytes())


def collect():
    CACHE.mkdir(parents=True,exist_ok=True)
    prices = {}
    coverage = []
    for code in CODES + ['sh000001']:
        data = fetch('s',code,SINA.format(code))
        tx = fetch('t',code,QQ.format(code))['data'][code]['day']
        bars = {s['day']:(s['open'],s['close']) for s in data if START<=s['day']<=END}
        assert list(bars)==[r[0] for r in tx if START<=r[0]<=END]
        if code=='sh000001':
            days = list(bars)
            continue
        assert all(float(r['volume'])>0 and float(r['high'])>=float(r['low']) for r in data
                   if r['day'] in bars)
        assert all(list(map(float,bars[r[0]]))==list(map(float,r[1:3])) for r in tx if r[0] in bars)
        p = ROOT/'baseline/quotes'/(code+'.csv')
        old = 0
        if p.exists():
            with p.open(encoding='utf-8-sig') as f:
                for r in csv.DictReader(f):
                    if r['date'] in bars:
                        assert list(map(float,bars[r['date']]))==[float(r['open']),float(r['close'])]
                        old += 1
        prices[code] = bars
        coverage.append([code,min(bars),max(bars),len(bars),old,SINA.format(code),QQ.format(code)])
    assert len(days)==523 and days==sorted(days)
    for code, series in prices.items():
        assert list(series)==[d for d in days if d>=min(series)] and min(series)<=('2025-02-27' if code=='sz159201' else START)
    with (HERE/'prices.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['date']+[c+'_'+k for c in CODES for k in ('open','close')])
        for d in days:
            w.writerow([d]+[x for c in CODES for x in prices[c].get(d,('',''))])
    with (HERE/'sources.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('ticker first last two_source_days baseline_days sina tencent'.split())
        w.writerows(coverage)
    print('matched ETF-days',sum(r[3] for r in coverage),'also matched baseline',sum(r[4] for r in coverage))


if __name__=='__main__':
    collect()
