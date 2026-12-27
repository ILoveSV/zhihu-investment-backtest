"""Compare stock and ETF prices from two daily price feeds. Token-free optional refresh, cache is local."""
import csv, json, concurrent.futures
from pathlib import Path
from urllib.request import Request, urlopen

HERE=Path(__file__).resolve().parent
CACHE=HERE.parents[1]/'.cache/highdiv'
STARTS={'sh600585':'2020-10-27','sz000333':'2021-05-18','sh601318':'2025-05-08',
        'sz000858':'2025-07-14','sh601225':'2025-07-14',
        'sh510880':'2020-10-27','sh000001':'2020-10-27'}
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
    source='https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol='+c+'&scale=240&ma=no&datalen=1750'
    bars=fetch(source,'s'+c)
    sina={x['day']:(x['open'],x['close']) for x in bars if start<=x['day']<=END}
    qq={}
    urls=[]
    for a,b in [('2020-10-27','2022-12-31'),('2023-01-01','2024-12-31'),('2025-01-01',END)]:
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
        if no_volume: print('check volume',c,len(no_volume),no_volume[:15])
    return c,sina,[c,start,END,len(sina),source,*(urls+['']*(3-len(urls)))]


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
        w.writerow('ticker start end days sina tencent_1 tencent_2 tencent_3'.split())
        w.writerows([r for c,_,r in results])
    print('asset-days checked',sum(map(len,pairs.values())))


if __name__=='__main__':
    main()
