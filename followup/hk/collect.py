"""Optional online refresh of the fixed HK sample, independent of replay.py."""
import csv, json, re
from pathlib import Path
from urllib.request import urlopen
from time import sleep

HERE = Path(__file__).resolve().parent
codes = ["00700","02800","09618","03690"]
prices, dividends, sources = {}, [], []
starts = ["2019-11-04","2019-11-04","2022-01-20","2023-01-05"]
opens = ["2019-11-05","2025-05-08","2025-05-09","2025-12-29","2026-06-12"]

def download(url, code, year):
    sleep(.2)
    with urlopen(url, timeout=25) as response:
        return response.read()

def write(name, header, rows):
    with (HERE/name).open("w", newline="",encoding="utf8") as f:
        w=csv.writer(f,lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)

def collect(fetch=download):
    for code,start in zip(codes, starts):
        prices[code]={}
        for year in range(2019,2026,2):
            if year+1<int(start[:4]): continue
            url=f"https://web.ifzq.gtimg.cn/appstock/app/kline/kline?param=hk{code},day,{year}-01-01,{year+1}-12-31,620"
            rows=json.loads(fetch(url,code,year))["data"]["hk"+code]["day"]
            sources.append(["hk"+code,rows[0][0],rows[-1][0],url])
            for row in rows:
                date=row[0]
                if not start<=date<="2026-12-24" or float(row[5])<=0: continue
                assert date not in prices[code]
                prices[code][date]=[float(x) for x in row[1:3]]
                event=row[6] if len(row)>6 else {}
                desc=event.get("FHcontent","")
                if not desc or desc.startswith("实物分派"): continue
                m=re.search(r"([0-9.]+)(美元|港元)",desc)
                assert m and event["cqr"]==date,desc
                dividends.append(["hk"+code,date,event["paixiri"],m[1],"USD" if m[2]=="美元" else "HKD"])
    days=sorted(prices["00700"])
    for c,s in zip(codes,starts):
        assert sorted(prices[c])==[d for d in days if d>=s]
    assert len(days)==1759 and len(dividends)==26
    header=["date"]+["hk"+x for x in codes]
    def values(dates,i):
        return [[d]+[prices[c].get(d,["",""])[i] for c in codes] for d in dates]
    write("closes.csv",header,values(days,1))
    write("opens.csv",header,values(opens,0))
    write("dividends.csv",["ticker","ex","pay_vendor","per_share","currency"],dividends)
    write("sources.csv",["ticker","first_raw","last_raw","url"],sources)

if __name__=="__main__":
    collect()
