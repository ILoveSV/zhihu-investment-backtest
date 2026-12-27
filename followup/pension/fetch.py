"""Optional online validation of frozen NAVs against two Eastmoney views."""
import csv
import io
import json
import re
import time
from datetime import datetime, timezone, timedelta
from decimal import Decimal as D
from pathlib import Path
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
START, END = '2026-06-08', '2026-12-25'
TZ = timezone(timedelta(hours=8))
DOT = HERE.parents[1] / 'dot记录/银行螺丝钉_养老金第67至94期.json'
DATA = json.loads(DOT.read_text(encoding='utf-8'), parse_float=D)
CODES = [r['代码'] for r in DATA['起始既有证券份额']['持仓']]


def fetch(url):
    req = Request(url, headers={'Referer': 'https://fundf10.eastmoney.com/'})
    with urlopen(req, timeout=20) as f:
        return f.read().decode('utf-8-sig')


def nav_series(code):
    url = f'https://fund.eastmoney.com/pingzhongdata/{code}.js'
    js = fetch(url)
    assert re.search(r'var fS_code\s*=\s*"([0-9]+)"', js)[1] == code
    trend = re.search(r'var Data_netWorthTrend\s*=\s*(\[.*?\]);', js)[1]
    chart = {datetime.fromtimestamp(r['x']/1000, TZ).date().isoformat(): r['y']
             for r in json.loads(trend, parse_float=D)}
    rate = {r['除息日']:r['每份现金分红_元']
            for r in DATA['账户四只基金的窗内分红证据'] if r['份额代码']==code}
    days, diff = {}, None
    for page in range(1, 12):
        url = ('https://api.fund.eastmoney.com/f10/lsjz?fundCode='+code+
               f'&pageIndex={page}&pageSize=20&startDate={START}&endDate={END}')
        doc = json.loads(fetch(url))
        assert doc['ErrCode']==0 and doc['PageIndex']==page
        for r in doc['Data']['LSJZList']:
            d = r['FSRQ']
            assert START<=d<=END and d not in days
            assert D(r['DWJZ'])==chart[d] and D(r['DWJZ'])>0, (code,d,r)
            assert r['SHZT']=='开放赎回', (code,d,r)
            restricted = code=='022942' and ('2026-07-20'<=d<='2026-07-23'
                                              or '2026-10-26'<=d<='2026-10-29')
            assert r['SGZT']==('限制大额申购' if restricted else '开放申购'), (code,d,r)
            assert D(r['FHFCZ'] or '0') == rate.get(d,0)
            days[d] = r
        if len(days) == doc['TotalCount']:
            break
        time.sleep(.15)
    assert set(days)=={d for d in chart if START<=d<=END}
    for d,r in sorted(days.items()):
        new = D(r['LJJZ'])-D(r['DWJZ'])
        if diff is not None:
            assert new-diff==rate.get(d,0), (code,d,new,diff,rate.get(d))
        diff = new
    print(code,len(days),len(rate),'dividends')
    return {d:r['DWJZ'] for d,r in days.items()}


def main():
    frames = [nav_series(code) for code in CODES]
    days = sorted(frames[0])
    assert all(sorted(f)==days for f in frames)
    fp = io.StringIO()
    w = csv.writer(fp,lineterminator='\n')
    w.writerow(['date',*CODES])
    w.writerows([d,*[f[d] for f in frames]] for d in days)
    path = HERE/'nav.csv'
    if path.exists():
        assert path.read_bytes()==fp.getvalue().encode(), 'NAV revisions detected. Frozen data unchanged.'
    else:
        path.write_bytes(fp.getvalue().encode())


if __name__=='__main__':
    main()
