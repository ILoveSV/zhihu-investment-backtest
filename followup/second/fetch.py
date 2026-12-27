"""Download two-price confirmations and the Muyuan distribution ledger for verification."""
import csv
import json
import re
import io
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D
from pathlib import Path
from urllib.request import Request, urlopen

HERE=Path(__file__).resolve().parent
START,END='2020-10-09','2026-12-25'
MY,F,IDX='sz002714','sh510880','sh000001'
URL=('https://datacenter.eastmoney.com/securities/api/data/v1/get?reportName=RPT_F10_DIVIDEND_MAIN'
     '&columns=ALL&filter=(SECUCODE%3D%22002714.SZ%22)&pageNumber=1&pageSize=100')


def get(url):
    with urlopen(Request(url,headers={'Referer':'https://'+url.split('/')[2]+'/'}),timeout=20) as f:
        return json.load(f)


def store(name,header,rows):
    out=io.StringIO()
    w=csv.writer(out,lineterminator='\n')
    w.writerow(header.split())
    w.writerows(rows)
    raw=out.getvalue().encode()
    p=HERE/name
    if p.exists():
        assert p.read_bytes()==raw,'Source revised. Preserve existing '+name
    else:
        p.write_bytes(raw)


def load(code):
    links=['https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/'
           f'CN_MarketData.getKLineData?symbol={code}&scale=240&ma=no&datalen=2000']
    bars={r['day']:r for r in get(links[0]) if START<=r['day']<=END}
    qt={}
    for a,b in [(START,'2022-12-31'),('2023-01-01','2024-12-31'),('2025-01-01',END)]:
        u=f'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={code},day,{a},{b},625,'
        links.append(u)
        qt.update({r[0]:r for r in get(u)['data'][code]['day'] if a<=r[0]<=b})
    assert sorted(bars)==sorted(qt)
    quotes={}
    divs={}
    for d,r in sorted(qt.items()):
        _,op,cl,hi,lo,vol,*events=r
        if code!=IDX:
            s=bars[d]
            assert all(D(s[k])==D(x) for k,x in zip(['open','close','high','low'],[op,cl,hi,lo])),(code,d)
            assert D(s['volume'])>0 and D(vol)>0
        quotes[d]=(op,cl)
        if code==MY and events:
            assert len(events)==1
            divs[d]=events[0]
    print(code,len(quotes),'sessions',len(divs),'Muyuan events')
    return quotes,divs,[code,*links,URL if code==MY else '']


def main():
    with ThreadPoolExecutor(3) as pool:
        rows=list(pool.map(load,[MY,F,IDX]))
    my,divs,_=rows[0]
    etf=rows[1][0]
    calendar=list(rows[2][0])
    print('Missing',sorted(set(calendar)-set(my)),sorted(set(calendar)-set(etf)))
    assert list(etf)==calendar
    with (HERE.parent/'highdiv/prices.csv').open(encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            assert tuple(D(r[F+'_'+s]) for s in ['open','close'])==tuple(map(D,etf[r['date']]))
    evidence=[]
    data=get(URL)['result']
    assert data['pages']==1
    for r in data['data']:
        ex=(r['EX_DIVIDEND_DATE'] or '')[:10]
        if START<=ex<=END:
            obj=divs.pop(ex)
            rec,pay=r['EQUITY_RECORD_DATE'][:10],r['PAY_CASH_DATE'][:10]
            new,cash=re.fullmatch(r'10(?:转([0-9.]+))?派([0-9.]+)元',r['IMPL_PLAN_PROFILE']).groups()
            assert rec==obj['djr'] and ex==obj['cqr']
            assert abs(D(cash)-D(obj['fh_sh']))<D('.00001')
            assert (new and '转'+new+'股' in obj['FHcontent']) or (not new and '转' not in obj['FHcontent'])
            evidence.append([rec,ex,pay,D(cash)/10,D(new or 0)/10,r['INFO_CODE']])
    assert not divs and len(evidence)==7
    store('actions.csv','record ex pay cash extra_shares notice',sorted(evidence))
    store('sources.csv','symbol sina tencent1 tencent2 tencent3 eastmoney',[r[2] for r in rows])
    store('prices.csv','date sz002714_open sz002714_close sh510880_open sh510880_close',
          [[d,*my.get(d,('','')),*etf[d]] for d in calendar])


if __name__=='__main__':
    main()
