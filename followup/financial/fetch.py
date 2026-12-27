"""Online cross-check of local prices and announced dividends."""
from pathlib import Path
from urllib.request import urlopen,Request
from decimal import Decimal as D
from concurrent.futures import ThreadPoolExecutor
import csv, json, re, io, sys

HERE=Path(__file__).resolve().parent
STARTS=dict.fromkeys(['sh601318','sh600030','sh600036','sz300059'],'2019-11-01')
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
    start='2019-11-01'
    end=END
    urls=['https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/'
          f'CN_MarketData.getKLineData?symbol={sym}&scale=240&ma=no&datalen=2000']
    bars={r['day']:r for r in get(urls[0]) if start<=r['day']<=end}
    if sym=='sh000001':
        return sym,sorted(bars),[],urls+['']
    prices,divs={},[]
    for d,r in sorted(bars.items()):
        assert D(r['volume'])>0 and D(r['low'])<=min(D(r['open']),D(r['close']))<=max(
            D(r['open']),D(r['close']))<=D(r['high']), (d,r)
        prices[d]=(r['open'],r['close'])
    sec=sym[2:]+'.'+sym[:2].upper()
    url=('https://datacenter.eastmoney.com/securities/api/data/v1/get?reportName=RPT_F10_DIVIDEND_MAIN'
         f'&columns=ALL&filter=(SECUCODE%3D%22{sec}%22)&pageNumber=1&pageSize=100')
    urls.append(url)
    events=get(url)['result']
    assert events['pages']==1
    for r in events['data']:
        ex=(r['EX_DIVIDEND_DATE'] or '')[:10]
        if start<=ex<=end:
            pattern=re.fullmatch('10(?:转([0-9.]+))?派([0-9.]+)元',r['IMPL_PLAN_PROFILE'])
            amt,bonus=D(pattern[2])/10,D(pattern[1] or 0)/10

            divs.append([sym,r['EQUITY_RECORD_DATE'][:10],ex,r['PAY_CASH_DATE'][:10],amt,bonus,r['INFO_CODE']])

    print(sym,len(prices),len(divs),flush=True)
    return sym,prices,sorted(divs),urls


def main():
    with ThreadPoolExecutor(4) as pool:
        frames=list(pool.map(load,[*STARTS,'sh000001']))
    days=frames[-1][1]
    for k,p,_,_ in frames[:-1]:
        gaps=sorted(d for d in days if d not in p)
        if gaps:
            assert k=='sh600030' and len(gaps)==6 and gaps[0]=='2022-01-19' and gaps[-1]=='2022-01-26'
            print(k,'no trades',len(gaps),gaps[:2],gaps[-2:])
        assert set(p)<=set(days)
    check={k:p for k,p,_,_ in frames}
    if '--sohu' in sys.argv:
        for k in STARTS:
            url='https://q.stock.sohu.com/hisHq?code=cn_'+k[2:]+'&start=20191101&end=20261225'
            with urlopen(url,timeout=20) as f:
                daily=json.loads(f.read().decode('gb18030'))[0]['hq']
            sohu={r[0]:(r[1],r[2]) for r in daily}
            gaps=sorted(set(check[k])-set(sohu))
            assert not gaps,gaps[:10]
            assert all(tuple(map(D,sohu[d]))==tuple(map(D,check[k][d]))
                       for d in check[k] if d in sohu)
            print(k,len(check[k])-len(gaps),'matching open/close pairs',len(gaps),'gaps')
    for name,group in [('prices.csv',frames[:2]),('market.csv',frames[2:4])]:
        save(name,'date '+' '.join(k+'_'+side for k,*_ in group for side in ('open','close')),
             ([d]+[x for _,p,_,_ in group for x in p.get(d,('',''))] for d in days))
    save('dividends.csv','code record ex pay per_share bonus notice',[r for _,_,events,_ in frames for r in events])
    save('sources.csv','code sina eastmoney',[[k,*urls] for k,_,_,urls in frames])


if __name__=='__main__':
    main()
