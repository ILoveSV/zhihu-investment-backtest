"""Compare ETF prices from two daily price feeds. Token-free optional refresh, cache is local."""
import csv, json, concurrent.futures
from pathlib import Path
from urllib.request import Request, urlopen

HERE=Path(__file__).resolve().parent
CACHE=HERE.parents[1]/'.cache/core'
STARTS={'sh513100':'2022-04-06','sh513130':'2022-04-06','sz159601':'2022-04-06',
        'sh513500':'2024-07-09','sz159201':'2025-07-24',
        'sz159259':'2026-08-19','sh518850':'2026-08-25','sh000001':'2022-04-06'}
END='2026-12-25'


def fetch(url,p):
    path=CACHE/(p+'.json')
    if not path.exists():
        req=Request(url,headers={'Referer':'https://'+url.split('/')[2]+'/'})
        with urlopen(req,timeout=20) as r:
            data=r.read()
        json.loads(data)
        path.write_bytes(data)
    return json.loads(path.read_bytes())


def load(c):
    start=STARTS[c]
    source='https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol='+c+'&scale=240&ma=no&datalen=1280'
    bars=fetch(source,'s'+c)
    sina={x['day']:(x['open'],x['close']) for x in bars if start<=x['day']<=END}
    qq={}
    urls=[]
    for a,b in [('2022-04-01','2024-07-31'),('2024-08-01',END)]:
        if b<start:
            continue
        url=f'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={c},day,{a},{b},625,'
        rows=fetch(url,a+c)['data'][c]['day']
        for r in rows:
            if start<=r[0]<=END:
                qq[r[0]]=r[1:3]
        urls.append(url)
    print(c,len(sina),min(sina),max(sina),len(qq),min(qq),max(qq),flush=True)
    assert set(sina)==set(qq), (c,sorted(set(sina)^set(qq))[:5])
    if c!='sh000001':
        missing=[d for d in sina if tuple(map(float,sina[d]))!=tuple(map(float,qq[d]))]
        assert not missing,(c,len(missing),missing[:5])
        no_volume=[x['day'] for x in bars if x['day'] in sina and float(x['volume'])<=0]
        assert no_volume==(['2023-12-'+d for d in ('11','12','13','14','18','19')] if c=='sz159601' else [])
    return c,sina,[c,start,END,len(sina),source,urls[0],urls[1] if len(urls)>1 else '']


def main():
    CACHE.mkdir(exist_ok=True,parents=True)
    with concurrent.futures.ThreadPoolExecutor(3) as executor:
        results=list(executor.map(load,STARTS))
    pairs={c:s for c,s,_ in results}
    dates=sorted(pairs.pop('sh000001'))
    for c,s in pairs.items():
        assert list(s)==[d for d in dates if d>=STARTS[c]],c
    with (HERE/'prices.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['date']+[c+'_'+k for c in pairs for k in ('open','close')])
        for d in dates:
            w.writerow([d]+[x for c in pairs for x in pairs[c].get(d,('',''))])
    with (HERE/'sources.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('ticker start end days sina tencent_1 tencent_2'.split())
        w.writerows([r for c,_,r in results])
    print('ETF-days checked',sum(map(len,pairs.values())))


if __name__=='__main__':
    main()
