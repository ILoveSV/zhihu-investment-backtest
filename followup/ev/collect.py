"""Optional Sina daily stock refresh, no login."""
import csv,json,concurrent.futures
from urllib.request import urlopen,Request
from urllib.parse import urlencode
from pathlib import Path

HERE=Path(__file__).resolve().parent
END='2026-12-25'
START='2020-10-12'
RANGES={k:(START,END) for k in ('sz300033','sh600588','sz002594','sh000001')}


def fetch(url):
    req=Request(url,headers={'Referer':'https://'+url.split('/')[2]+'/'})
    try:
        with urlopen(req,timeout=8) as f: return json.loads(f.read())
    except Exception as e:
        print(url,str(e))
        raise


def collect(c):
    begin,end=RANGES[c]
    url=f'https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol={c}&scale=240&ma=no&datalen=1900'
    for n in (1900,1800,1750,1600):
        url=url.split('datalen=')[0]+'datalen='+str(n)
        try:
            raw=fetch(url)
            if raw and raw[0]['day']<=begin:break
        except Exception:
            continue
    else:raise ValueError(c)
    bars={r['day']:[r['open'],r['close']] for r in raw if begin<=r['day']<=end}
    assert all(float(r['volume'])>0 for r in raw if r['day'] in bars)
    return c,bars,[c,begin,end,len(bars),url]


def main():
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        data=list(pool.map(collect,RANGES))
    prices={c:bars for c,bars,_ in data}
    days=list(prices.pop('sh000001'))
    for c,bars in prices.items():
        missing=[d for d in days if RANGES[c][0]<=d<=RANGES[c][1] and d not in bars]
        assert not missing,(c,missing)
    with (HERE/'prices.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['date']+[c+'_'+k for c in prices for k in ('open','close')])
        for d in days:
            w.writerow([d]+[x for c in prices for x in prices[c].get(d,['',''])])
    with (HERE/'sources.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('ticker start end count sina'.split())
        w.writerows([r for _,_,r in data])


if __name__=='__main__':main()
