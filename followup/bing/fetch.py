"""Optional online cross-check. Keep already archived prices unchanged on discrepancies."""
import csv
import io
import json
from decimal import Decimal as D
from pathlib import Path
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
ETF = HERE.parents[1]/'baseline/quotes/sh512800.csv'
START, END = '2026-01-14', '2026-12-25'


def fetch(url):
    with urlopen(Request(url,headers={'Referer':'https://finance.sina.com.cn/'}),timeout=20) as f:
        return json.load(f)


def security(sym):
    qt = fetch('https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param='+
               f'{sym},day,{START},{END},300,')['data'][sym]['day']
    sina = fetch('https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/'
                 f'CN_MarketData.getKLineData?symbol={sym}&scale=240&ma=no&datalen=600')
    daily = {r['day']:r for r in sina if START<=r['day']<=END}
    assert [r[0] for r in qt]==sorted(daily)
    rows = {}
    for d,op,cl,hi,lo,vol,*events in qt:
        other = daily[d]
        assert D(vol)>0 and D(other['volume'])>0
        for k,x in zip(['open','close','high','low'],[op,cl,hi,lo]):
            assert D(x)==D(other[k]), (sym,d,k,x,other[k])
        assert not events or all(e['FHcontent'].startswith('10派') for e in events)
        div = sum(D(e['fh_sh'])/10 for e in events)
        if div:
            assert len(events)==1 and events[0]['cqr']==d and events[0]['djr']==prev
        rows[d]=(op,cl,div)
        prev=d
    print(sym,len(rows),'sessions',sum(r[2] for r in rows.values()),'dividends per share')
    return rows


def main():
    frames = [security(k) for k in ('sz000001','sh600036','sh512800')]
    with ETF.open(encoding='utf-8-sig') as f:
        etf = {r['date']:r for r in csv.DictReader(f) if START<=r['date']<=END}
    assert all(list(f)==list(etf) for f in frames)
    assert all(D(r['open'])==D(frames[2][d][0]) and D(r['close'])==D(frames[2][d][1])
               and frames[2][d][2]==0 for d,r in etf.items())
    buf = io.StringIO()
    w = csv.writer(buf,lineterminator='\n')
    w.writerow(['date','pa_open','pa_close','pa_div','cmb_open','cmb_close','cmb_div'])
    for d in etf:
        w.writerow([d,*frames[0][d],*frames[1][d]])
    p = HERE/'prices.csv'
    raw = buf.getvalue().encode('utf-8')
    if p.exists():
        assert p.read_bytes()==raw,'Market data changed. Original sample retained.'
    else:
        p.write_bytes(raw)


if __name__=='__main__':
    main()
