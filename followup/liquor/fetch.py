"""Online cross-check of local prices and announced dividends."""
from pathlib import Path
from urllib.request import urlopen,Request
from decimal import Decimal as D
from concurrent.futures import ThreadPoolExecutor
import csv, json, re, io, sys

HERE=Path(__file__).resolve().parent
STARTS=dict.fromkeys(['sh600519','sz000858','sh601318'],'2019-04-08')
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
    start='2019-04-08'
    end='2019-11-06' if sym=='sh601318' else END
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
            amt=D(re.fullmatch('10派([0-9.]+)元',r['IMPL_PLAN_PROFILE'])[1])/10

            divs.append([sym,r['EQUITY_RECORD_DATE'][:10],ex,r['PAY_CASH_DATE'][:10],amt,r['INFO_CODE']])

    print(sym,len(prices),len(divs),flush=True)
    return sym,prices,sorted(divs),urls


def main():
    with ThreadPoolExecutor(3) as pool:
        frames=list(pool.map(load,[*STARTS,'sh000001']))
    days=frames[-1][1]
    for k,p,_,_ in frames[:-1]:
        gaps=sorted(d for d in days if (k!='sh601318' or d<='2019-11-06') and d not in p)
        if gaps:
            print(k,'no trades',len(gaps),gaps[:2],gaps[-2:])
        assert set(p)<=set(days)
    check={k:p for k,p,_,_ in frames}
    for file,code in [('first','sz000858'),('repair','sh600519')]:
        n=0
        with (HERE.parent/file/'prices.csv').open(encoding='utf-8-sig') as fp:
            for r in csv.DictReader(fp):
                if r[code+'_close']:
                    assert tuple(map(D,check[code][r['date']]))==tuple(D(r[code+'_'+k]) for k in ['open','close'])
                    n+=1
        print(file,code,n,'independent archived checks')
    if '--sohu' in sys.argv:
        for k in STARTS:
            url='https://q.stock.sohu.com/hisHq?code=cn_'+k[2:]+'&start=20190408&end=20261225'
            with urlopen(url,timeout=20) as f:
                daily=json.loads(f.read().decode('gb18030'))[0]['hq']
            sohu={r[0]:(r[1],r[2]) for r in daily}
            gaps=sorted(set(check[k])-set(sohu))
            assert all('2019-06-17'<=d<='2019-07-01' for d in gaps)
            assert all(tuple(map(D,sohu[d]))==tuple(map(D,check[k][d]))
                       for d in check[k] if d in sohu)
            print(k,len(check[k])-len(gaps),'matching open/close pairs',len(gaps),'gaps')
    save('prices.csv','date '+' '.join(k+'_'+side for k in STARTS for side in ('open','close')),
         ([d]+[x for _,p,_,_ in frames[:-1] for x in p.get(d,('',''))] for d in days))
    save('dividends.csv','code record ex pay per_share notice',[r for _,_,events,_ in frames for r in events])
    save('sources.csv','code sina eastmoney',[[k,*urls] for k,_,_,urls in frames])


if __name__=='__main__':
    main()
