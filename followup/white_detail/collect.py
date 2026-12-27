"""Rebuild detailed public holdings and independent price extracts in a cache folder."""
import csv
import json
from pathlib import Path
import re
from decimal import Decimal as D
from urllib.request import Request, urlopen
import time
import sys
from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT/'.cache/white_detail'
OUT.mkdir(parents=True,exist_ok=True)
BARS = 'https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol={}&scale=240&ma=no&datalen=680'
EVENTS = 'https://fundf10.eastmoney.com/fhsp_{}.html'
REPO = ('204001','131810','888880')
START, END = '2024-09-26','2026-08-07'


def read(f):
    with f.open(encoding='utf-8-sig') as fp:
        return list(csv.DictReader(fp))


def save(name, titles, rows):
    with (OUT/name).open('w', newline='', encoding='utf-8') as f:
        w = csv.writer(f,lineterminator='\n')
        w.writerow(titles.split())
        w.writerows(rows)


def extract(folder):
    ledger = read(HERE.parent/'white_nav/ledger.csv')
    todo = {r['date']:r for r in ledger if r['log_hint']=='lots'}
    found = {}
    for path in sorted(folder.glob('id[0-9]*')):
        doc = BeautifulSoup(path.read_bytes(),'html.parser')
        for row in doc.select('tr[onclick^="zc_toggle"]'):
            date = row.td.get_text(strip=True)
            if date not in todo:
                continue
            assert date not in found
            log = row.find_next_sibling('tr').get_text(' ',strip=True).split('【实盘日志】')[-1]
            assert log.startswith('可用资金:') and '持仓明细' in log
            n = re.search(r'共计(\d+)条',log)
            holdings = re.findall(r'(\d{6}),[^ ]+ ([\d.]+) \* ([\d.]+) = ([\d.]+)',log)
            assert len(holdings)==len(re.findall(r'\d{6},',log))
            found[date] = (log.split(':')[1].split()[0],n[1] if n else '',holdings)
    assert set(found) == set(todo)
    codes = set()
    cash, positions = [], {}
    for date,(amount,count,items) in sorted(found.items()):
        cash.append((date,amount,count))
        for code,shares,mark,value in items:
            positions.setdefault(date[:4],[]).append([date,code,shares,mark,value])
            if START<=date<=END and code not in REPO:
                codes.add(code)
    save('cash.csv','date available count',cash)
    for y,rows in positions.items():
        save('holdings'+y+'.csv','date code shares displayed_price value',rows)
    return sorted(codes|{'510300'})


def fetch(url, file):
    if not file.exists():
        time.sleep(.2)
        with urlopen(Request(url,headers={'Referer':'https://'+url.split('/')[2]+'/'}),timeout=15) as f:
            data = f.read()
        if url == EVENTS.format(file.stem[2:]):
            assert b'fhxq' in data
        else:
            assert json.loads(data)
        file.write_bytes(data)
    return file.read_bytes()


def collect(codes):
    sources,events = [],[]
    prices={}

    days = {r['date'] for r in read(HERE.parent/'white_nav/ledger.csv') if START<=r['date']<=END}
    for code in codes+['000001']:
        ticker = ('sz' if code.startswith('1') else 'sh')+code
        url = BARS.format(ticker)
        data = json.loads(fetch(url,OUT/(ticker+'.json')))
        q = {r['day']:r for r in data if START<=r['day']<=END}
        if code=='000001':
            assert set(q)==days
            continue
        assert days==set(q)
        prices[code]=q
        print(ticker,len(q),len(days-set(q)),list(sorted(days-set(q)))[:3],flush=True)
        file = ROOT/'.cache/fhsp'/(ticker+'.html')
        if not file.is_file():
            file = OUT/(ticker+'.html')
        page = BeautifulSoup(fetch(EVENTS.format(code),file).decode(),'html.parser')
        assert code in page.title.get_text()
        for label,n in [('除息日',5),('拆分折算日',4)]:
            table, = (t for t in page.select('table') if label in t.get_text())
            for row in table.select('tbody tr'):
                fields = [e.get_text(strip=True) for e in row.select('td')]
                if len(fields)==1 and '暂无' in fields[0]:
                    continue
                assert len(fields)==n
                day = fields[2] if n==5 else fields[1]
                if not START<=day<=END:
                    continue
                if n==5:
                    amt = D(re.fullmatch(r'每10份派现金([0-9.]+)元',fields[3])[1])/10
                    events.append([code,'dividend',day,day,str(amt),fields[4]])
                else:
                    before,after=fields[3].split(':')
                    events.append([code,'split',day,min(d for d in days if d>day),str(D(after)/D(before)),''])
        sources.append([code,len(q),url,EVENTS.format(code)])
    for i in range(0,len(codes),4):
        batch=codes[i:i+4]
        fields=['open','high','low','close','volume']
        columns = ['date']+[c+'_'+f for c in batch for f in fields]
        save(f'bars{i//4+1}.csv',' '.join(columns),
             [[d]+[prices[c][d][f] for c in batch for f in fields] for d in sorted(days)])
    save('sources.csv','code quotes url actions',sources)
    save('events.csv','code type source_date effective amount pay',sorted(events))


if __name__=='__main__':
    collect(extract(Path(sys.argv[1])))
