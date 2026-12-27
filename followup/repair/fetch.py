"""Online cross-check of local prices and announced dividends."""
from pathlib import Path
from urllib.request import urlopen,Request
from decimal import Decimal as D
from concurrent.futures import ThreadPoolExecutor
import csv, json, re, io

HERE=Path(__file__).resolve().parent
STARTS={'sh601888':'2020-04-20','sh600009':'2020-04-20','sh600519':'2025-05-08','sz000858':'2025-05-08'}
END='2026-12-25'


def get(url):
    with urlopen(Request(url,headers={'Referer':'https://'+url.split('/')[2]+'/'}),timeout=20) as f:
        return json.load(f)


def save(name,header,rows):
    buf=io.StringIO()
    w=csv.writer(buf,lineterminator='\n')
    w.writerow(header.split())
    w.writerows(rows)
    p=HERE/name
    raw=buf.getvalue().encode()
    if p.exists():
        assert raw==p.read_bytes(),name+' differs. Frozen version retained.'
    else:
        p.write_bytes(raw)


def load(sym):
    start=STARTS.get(sym,'2020-04-20')
    urls=['https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/'
          f'CN_MarketData.getKLineData?symbol={sym}&scale=240&ma=no&datalen=2000']
    bars={r['day']:r for r in get(urls[0]) if start<=r['day']<=END}
    qt={}
    for a,b in [('2020-04-20','2021-12-31'),('2022-01-01','2023-12-31'),
                ('2024-01-01','2024-12-31'),('2025-01-01',END)]:
        if b<start:
            urls.append('')
            continue
        url=f'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,{a},{b},625,'
        urls.append(url)
        qt.update({r[0]:r for r in get(url)['data'][sym]['day'] if start<=r[0]<=END})
    assert sorted(qt)==sorted(bars),(sym,sorted(set(qt)^set(bars))[:8])
    prices,divs={},[]
    if sym=='sh000001':
        return sym,sorted(bars),[],urls+['']
    qdiv={}
    for d in sorted(qt):
        _,op,cl,hi,lo,vol,*ev=qt[d]
        r=bars[d]
        assert all(D(x)==D(r[k]) for x,k in zip((op,cl,hi,lo),('open','close','high','low'))),(sym,d,r,qt[d])
        assert D(vol)>0 and D(r['volume'])>0,(sym,d)
        prices[d]=(op,cl)
        for e in ev:
            assert '派' in e['FHcontent'],(sym,d,e)
            qdiv[d]=D(e['fh_sh'])/10
    sec=sym[2:]+'.'+sym[:2].upper()
    url=('https://datacenter.eastmoney.com/securities/api/data/v1/get?reportName=RPT_F10_DIVIDEND_MAIN'
         f'&columns=ALL&filter=(SECUCODE%3D%22{sec}%22)&pageNumber=1&pageSize=100')
    urls.append(url)
    events=get(url)['result']
    assert events['pages']==1
    for r in events['data']:
        ex=(r['EX_DIVIDEND_DATE'] or '')[:10]
        if start<=ex<=END:
            amt=D(re.fullmatch('10派([0-9.]+)元',r['IMPL_PLAN_PROFILE'])[1])/10
            assert abs(amt-qdiv.pop(ex))<D('.0001'),(sym,ex,amt,qdiv)
            divs.append([sym,r['EQUITY_RECORD_DATE'][:10],ex,r['PAY_CASH_DATE'][:10],amt,r['INFO_CODE']])
    assert not qdiv,qdiv
    print(sym,len(prices),len(divs),flush=True)
    return sym,prices,sorted(divs),urls


def main():
    with ThreadPoolExecutor(3) as pool:
        frames=list(pool.map(load,[*STARTS,'sh000001']))
    days=frames[-1][1]
    for k,p,_,_ in frames[:-1]:
        gaps=sorted(d for d in days if d>=STARTS[k] and d not in p)
        if gaps:
            print(k,'no trades',len(gaps),gaps[:2],gaps[-2:])
        assert set(p)<=set(days)
    save('prices.csv','date '+' '.join(k+'_'+side for k in STARTS for side in ('open','close')),
         ([d]+[x for _,p,_,_ in frames[:-1] for x in p.get(d,('',''))] for d in days))
    save('dividends.csv','code record ex pay per_share notice',[r for _,_,events,_ in frames for r in events])
    save('sources.csv','code sina qq1 qq2 qq3 qq4 eastmoney',[[k,*urls] for k,_,_,urls in frames])


if __name__=='__main__':
    main()
