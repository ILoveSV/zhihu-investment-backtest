"""Optional verification against Sina and Tencent, no login."""
import csv,json,concurrent.futures
from urllib.request import urlopen,Request
from urllib.parse import urlencode
from pathlib import Path

HERE=Path(__file__).resolve().parent
END='2026-12-25'
START='2020-03-10'
RANGES={'sz300750':(START,END),'sz000858':(START,END),'sz002714':(START,'2020-05-15'),
        'sz000063':('2020-05-14','2021-05-21'),'sz000002':('2020-05-14','2021-05-21'),
        'sz300136':('2020-05-14','2021-05-21'),'sh000001':(START,END)}


def fetch(url):
    req=Request(url,headers={'Referer':'https://'+url.split('/')[2]+'/'})
    with urlopen(req,timeout=20) as f:
        return json.loads(f.read())


def collect(c):
    begin,end=RANGES[c]
    url=f'https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol={c}&scale=240&ma=no&datalen=1900'
    raw=fetch(url)
    bars={r['day']:[r['open'],r['close']] for r in raw if begin<=r['day']<=end}
    assert all(float(r['volume'])>0 for r in raw if r['day'] in bars)
    other={}
    urls=[]
    for lo,hi in [(START,'2021-12-31'),('2022-01-01','2023-12-31'),('2024-01-01','2025-12-31'),('2026-01-01',END)]:
        if lo>end:continue
        path=f'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={c},day,{lo},{hi},625,'
        urls.append(path)
        for r in fetch(path)['data'][c]['day']:
            if begin<=r[0]<=end:other[r[0]]=r[1:3]
    print(c,len(bars),len(other),list(set(bars)^set(other))[:4])
    assert set(bars)==set(other)
    if c!='sh000001':
        bad=[d for d in bars if list(map(float,bars[d]))!=list(map(float,other[d]))]
        assert not bad,(c,len(bad),bad[:3])
    return c,bars,[c,begin,end,len(bars),url,*(urls+['']*(4-len(urls)))]


def main():
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        data=list(pool.map(collect,RANGES))
    prices={c:bars for c,bars,_ in data}
    days=list(prices.pop('sh000001'))
    for c,bars in prices.items():
        missing=[d for d in days if RANGES[c][0]<=d<=RANGES[c][1] and d not in bars]
        assert missing==(['2021-03-31'] if c=='sz000063' else []), (c,missing)
    with (HERE/'prices.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['date']+[c+'_'+k for c in prices for k in ('open','close')])
        for d in days:
            w.writerow([d]+[x for c in prices for x in prices[c].get(d,['',''])])
    with (HERE/'sources.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('ticker start end count sina tx1 tx2 tx3 tx4'.split())
        w.writerows([r for _,_,r in data])


if __name__=='__main__':main()
