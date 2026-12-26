"""Materialise the quote feeds. The stored CSV suffices for offline checks."""
import argparse
import csv
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
QUOTES = HERE.parent / 'baseline' / 'quotes'
SINA = 'https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol={}&scale=240&ma=no&datalen={}'
QQ = 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={},day,2024-12-01,2026-12-25,600,qfq'
URLS = {'sina': SINA.format('sz399006',620),
        'sse': QQ.format('sh000001'), 'csi': QQ.format('sh000300'),
        'tencent': QQ.format('sz399006'),
        'szse': 'https://www.szse.cn/api/market/ssjjhq/getHistoryData?marketId=1&code=399006&cycleType=32',
        'sh510300': SINA.format('sh510300',350), 'sz159915': SINA.format('sz159915',350)}


def quotes(name):
    with (QUOTES / (name + '.csv')).open(encoding='utf-8-sig') as f:
        return {r['date']:r['close'] for r in csv.DictReader(f)}


def validate(rows):
    ix = {'sse':quotes('sse_price_index'), 'csi':quotes('csi300_price_index')}
    etf = {code:quotes(code) for code in ['sh510300','sz159915']}
    days = [r['date'] for r in rows]
    assert days == sorted(ix['csi']) == sorted(ix['sse']) and len(days) == 503
    for field, n in [('sina',503),('szse',201),('sh510300',350),('sz159915',350)]:
        assert [r['date'] for r in rows if r[field]] == days[-n:], field
    for row in rows:
        d = row['date']
        for key in ['sse','csi','tencent','szse']:
            if key == 'szse' and not row[key]:
                continue
            value = row['sina'] if key in ['tencent','szse'] else ix[key][d]
            assert abs(float(row[key])-float(value)) <= .00500001, (key,d)
        for code in etf:
            if d in etf[code]:
                assert float(row[code]) == float(etf[code][d]), (code,d)
    print('PASS 503 index closes × 3, 201 SZSE checks, 261 ETF closes × 2')


def collect(cache, download):
    cache.mkdir(exist_ok=True, parents=True)
    data = {}
    for key,url in URLS.items():
        dest = cache / (key+'.json')
        if download:
            subprocess.run(['curl','-fsSL','--max-time','30',url,'-o',str(dest)], check=True)
        data[key] = json.loads(dest.read_bytes())
    series = {}
    for key in ('sina','sh510300','sz159915'):
        series[key] = {r['day']:r['close'] for r in data[key]}
    for key,symbol in [('tencent','sz399006'),('csi','sh000300'),('sse','sh000001')]:
        series[key] = {r[0]:r[2] for r in data[key]['data'][symbol]['day']}
    series['szse'] = {r[0]:r[2] for r in data['szse']['data']['picupdata']}
    rows = [dict(date=d, **{k:m.get(d,'') for k,m in series.items()})
            for d in sorted(quotes('csi300_price_index'))]
    # The rolling endpoints can lose older observations. Never truncate the archive.
    validate(rows)
    with (HERE/'closes.csv').open('w', newline='',encoding='utf-8') as f:
        w = csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--download',action='store_true',help='Re-fetch rolling feeds. Fails if window changed.')
    p.add_argument('--from-cache', type=Path)
    args = p.parse_args()
    if not (args.download or args.from_cache):
        with (HERE/'closes.csv').open(encoding='utf-8') as f:
            validate(list(csv.DictReader(f)))
    else:
        collect(args.from_cache or HERE.parent/'.cache'/'quotes', args.download)
