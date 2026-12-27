"""Scan public announcement titles for trading suspensions during the replay."""
from pathlib import Path
import csv
import re
import json
from urllib.request import Request, urlopen
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/'.cache/white_detail'
API = 'https://api.fund.eastmoney.com/f10/JJGG?fundcode={}&pageIndex={}&pageSize=100&type=0'
START, END = '2024-09-26', '2026-08-07'


def gather(code):
    seen = {}
    for p in range(1,20):
        f = OUT/f'JJGG_{code}_{p}.json'
        if not f.exists():
            time.sleep(.45)
            req = Request(API.format(code,p),headers={'Referer':'https://fundf10.eastmoney.com/'})
            with urlopen(req,timeout=15) as resp:
                raw = resp.read()
            a = json.loads(raw)['Data']
            f.write_bytes(raw)
        else:
            a = json.loads(f.read_bytes())['Data']
        if not a:
            break
        for entry in a:
            if START<=entry['PUBLISHDATEDesc']<=END:
                seen[entry['ID']] = (entry['PUBLISHDATEDesc'],entry['TITLE'])
        if a[-1]['PUBLISHDATEDesc'] < START:
            break
    else:
        raise RuntimeError(code)
    matches = sorted((d,code,k,t) for k,(d,t) in seen.items() if re.search('停牌|复牌|停复牌',t))
    print(code,len(seen),len(matches),flush=True)
    return [code,len(seen),len(matches),p,API.format(code,1)],matches


if __name__ == '__main__':
    with (OUT/'sources.csv').open() as f:
        codes = [r['code'] for r in csv.DictReader(f)]
    with ThreadPoolExecutor(3) as pool:
        a = list(pool.map(gather,codes))
    for path,header,data in [('scan.csv','code titles hits pages first_page',[r for r,x in a]),
                             ('hits.csv','published code id title',sorted(v for r,x in a for v in x))]:
        with (OUT/path).open('w',newline='') as f:
            w=csv.writer(f,lineterminator='\n')
            w.writerow(header.split())
            w.writerows(data)
