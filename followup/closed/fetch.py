"""Public price and distribution history checks."""
from pathlib import Path
import csv,json,io,re
from urllib.request import Request,urlopen
from decimal import Decimal as D
from concurrent.futures import ThreadPoolExecutor

HERE=Path(__file__).resolve().parent
BEGIN,END='2015-06-23','2019-04-04'
BANK='sh601166'
BUILD='sh601668'
BROKERS='sh601211 sz000166 sh600030 sh600109'.split()
SMALL='sh600781 sz000737 sh600888 sh600078 sh600979 sz002016 sz002342 sh600354'.split()
GREE='sz000651'
CODES=[BANK,BUILD,*BROKERS,*SMALL,GREE]
RANGES={BANK:(BEGIN,END),BUILD:('2016-07-11','2016-09-30'),GREE:('2018-10-26',END)}
RANGES.update({c:('2016-07-12','2016-09-30') for c in BROKERS})
RANGES.update({c:('2016-09-29','2018-10-29') for c in SMALL})
SOHU='https://q.stock.sohu.com/hisHq?code=cn_{}&start=20150623&end=20190404'
SINA='https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol={}&scale=240&ma=no&datalen=3000'
ACTION='https://datacenter.eastmoney.com/securities/api/data/v1/get?reportName=RPT_F10_DIVIDEND_MAIN&columns=ALL&filter=(SECUCODE%3D%22{}%22)&pageNumber=1&pageSize=100'


def get(u,enc='utf8'):
    req=Request(u,headers={'Referer':'https://'+u.split('/')[2]+'/'})
    with urlopen(req,timeout=12) as r:
        return json.loads(r.read().decode(enc))


def price(c):
    a,b=RANGES.get(c,(BEGIN,END))
    return {v['day']:(float(v['open']),float(v['close'])) for v in get(SINA.format(c)) if a<=v['day']<=b and float(v['volume'])>0}

def actions(c):
    a,b=RANGES[c]
    r=get(ACTION.format(c[2:]+'.'+c[:2].upper()))['result']['data']
    result=[]
    for x in r:
        ex=(x['EX_DIVIDEND_DATE'] or '')[:10]
        if not a<=ex<=b:continue
        rec,pay=x['EQUITY_RECORD_DATE'][:10],x['PAY_CASH_DATE'][:10]
        plan=x['IMPL_PLAN_PROFILE']
        send,conv,cash=re.fullmatch(r'10(?:送([0-9.]+))?(?:转([0-9.]+))?派([0-9.]+)元',plan).groups()
        result.append((ex,c,rec,pay,plan,float((D(send or '0')+D(conv or '0'))/10),float(D(cash)/10),x.get('INFO_CODE')))
    return result

def save(path,rows):
    with (HERE/path).open('w',newline='') as f:csv.writer(f,lineterminator='\n').writerows(rows)

if __name__=='__main__':
    with ThreadPoolExecutor(4) as pool:
        cal,*data=pool.map(price,['sh000001',*CODES])
        q=dict(zip(CODES,data))
        for c in q:
            a,b=RANGES[c]
            gaps=[d for d in cal if a<=d<=b and d not in q[c]]
            print(c,len(gaps),gaps[:2],gaps[-2:],list(q[c].items())[:3],list(q[c].items())[-2:])
        for name,codes in [('initial',[BANK,BUILD,*BROKERS,GREE]),('basket',SMALL)]:
            rows=[['day',*[c+'_'+k for c in codes for k in ('open','close')]]]
            for d in sorted(cal):
                if name=='basket' and not '2016-09-29'<=d<='2018-10-29':continue
                rows.append([d,*[p for c in codes for p in q[c].get(d,('',''))]])
            save(name+'.csv',rows)
        evs=sorted(e for a in pool.map(actions,CODES) for e in a)
        assert len(evs)==15
        save('events.csv',[['ex','code','record','pay','plan','stock','dividend','info'],*evs])
