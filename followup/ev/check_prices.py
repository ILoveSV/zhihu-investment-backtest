"""Compare frozen daily open/close quotes with Sohu's unadjusted stock history."""
import csv
from decimal import Decimal as D
import json,re
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
SOHU = 'https://q.stock.sohu.com/hisHq?code=cn_{}&start=20201012&end=20261225'


DIV='https://datacenter.eastmoney.com/securities/api/data/v1/get?reportName=RPT_F10_DIVIDEND_MAIN&columns=ALL&filter=(SECUCODE%3D%22{}%22)&pageNumber=1&pageSize=100'


def check_events(code):
    from collect import fetch
    sec=code[2:]+'.'+code[:2].upper()
    articles=fetch(DIV.format(sec))['result']
    assert articles['pages']==1
    with (HERE/'events.csv').open(encoding='utf8', newline='') as f:
        expected={r['ex']:r for r in csv.DictReader(f) if r['ticker']==code}
    matched=set()
    for record in articles['data']:
        ex=(record['EX_DIVIDEND_DATE'] or '')[:10]
        if '2020-10-12'<=ex<='2026-12-25':
            r=expected[ex]
            assert record['EQUITY_RECORD_DATE'][:10]==r['record']
            assert record['PAY_CASH_DATE'][:10]==ex
            parsed=re.fullmatch(r'10(?:送([0-9.]+))?(?:转([0-9.]+))?派([0-9.]+)元',record['IMPL_PLAN_PROFILE'])
            assert parsed and ex not in matched
            assert tuple(D(x or 0) for x in parsed.groups())==tuple(
                D(r[k]) for k in ('stock_per_ten','transfer_per_ten','cash_per_ten'))
            matched.add(ex)
    assert matched==set(expected)
    print(code,len(matched),'distribution dates, shares and payouts verified')


def main():
    with (HERE/'prices.csv').open(encoding='utf8', newline='') as f:
        prices = list(csv.DictReader(f))
    assert len(prices)==1509
    for code in ('sz300033','sh600588','sz002594'):
        with urlopen(SOHU.format(code[2:]),timeout=16) as f:
            rows=json.loads(f.read().decode('gb18030'))[0]['hq']
        pair={r[0]:(D(r[1]),D(r[2])) for r in rows}
        source={r['date']:(D(r[code+'_open']),D(r[code+'_close'])) for r in prices}
        missing=sorted(set(source)-set(pair))
        differences=[(d,source[d],pair[d]) for d in source if d in pair and source[d]!=pair[d]]
        print(code,len(source)-len(missing)-len(differences),'matches',
              len(missing),'missing',missing[:5],len(differences),'disagreements',differences[:4])
        assert len(pair)==len(rows) and not missing and not differences
        check_events(code)


if __name__=='__main__':main()
