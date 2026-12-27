"""Optional online refresh. Require full agreement on OHLC before replacing the snapshot."""
from urllib.request import urlopen, Request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from decimal import Decimal as D
import csv, json, re

HERE = Path(__file__).resolve().parent
CODES = 'sh513820 sz159227 sh512980'.split()
SINA = 'https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol={}&scale=240&ma=no&datalen=680'
TX = 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={},day,2026-06-01,2026-12-25,250,'
DIV = 'https://fundf10.eastmoney.com/fhsp_{}.html'
def fetch(url):
    req = Request(url,headers={'Referer':'https://'+url.split('/')[2]+'/'})
    with urlopen(req, timeout=15) as f:
        return f.read()

def one(c):
    s, t, a = SINA.format(c), TX.format(c), DIV.format(c[2:])
    sina = json.loads(fetch(s))
    tx = json.loads(fetch(t))['data'][c]['day']
    html = fetch(a).decode('utf8')
    tables = [re.sub(r'\s+', ' ', re.sub(r'<.*?>', ' ', table))
              for table in re.findall(r'<table.*?</table>',html,re.S)]
    dividends, = [t for t in tables if '除息日' in t]
    splits, = [t for t in tables if '拆分折算日' in t]
    assert not any('2026-07-15'<=d<='2026-12-25'
                   for d in re.findall(r'2026-\d\d-\d\d',splits))
    data = re.findall(r'(2026-\d\d-\d\d) (2026-\d\d-\d\d) 每10份派现金([0-9.]+)元 (2026-\d\d-\d\d)',dividends)
    events = {(reg,ex,pay,D(amount)/10) for reg,ex,amount,pay in data
              if '2026-07-15'<=ex<='2026-12-28'}
    with (HERE/'dividends.csv').open() as f:
        assert events=={(r['registration'],r['ex'],r['pay'],D(r['per_share'])) for r in csv.DictReader(f)
                        if r['code']==c}
    prices = {r['day']:[r[k] for k in ['open','close','high','low']] for r in sina if '2026-06-12'<=r['day']<='2026-12-25'}
    assert all(float(r['volume'])>0 and float(r['high'])>float(r['low']) for r in sina if r['day'] in prices)
    assert [r[0] for r in tx if '2026-06-12'<=r[0]<='2026-12-25']==list(prices)
    for r in tx:
        if r[0] in prices:
            assert list(map(D,r[1:5]))==list(map(D,prices[r[0]])),(r,prices[r[0]])
    return prices,[c,s,t,a]

def main():
    with ThreadPoolExecutor(max_workers=3) as pool:
        raw = list(pool.map(one,CODES))
    days=[d for d in raw[0][0]]
    assert len(days)==134 and all(list(p)==days for p,_ in raw)
    with (HERE/'prices.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['day']+[c+'_'+k for c in CODES for k in ['open','close','high','low']])
        for d in days:w.writerow([d]+[x for p,_ in raw for x in p[d]])
    with (HERE/'sources.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['code','sina','tencent','distributions'])
        w.writerows(r for p,r in raw)
    print(len(days)*len(CODES),'daily bars verified')

if __name__=='__main__':main()
