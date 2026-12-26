"""Optional refresh from two public sources. Aborts if open or close differs."""
import csv
import json
import subprocess
from decimal import Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
START, END = '2026-06-08', '2026-12-25'


def get(url):
    raw = subprocess.check_output(['curl', '-fsSL', '--max-time', '20', url])
    return json.loads(raw)


def fetch(code):
    t = get('https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param='
            f'{code},day,{START},{END},250,')['data'][code]['day']
    # A trailing daily series. Once the start date has rolled off, keep the frozen CSV.
    s = get('https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/'
            f'CN_MarketData.getKLineData?symbol={code}&scale=240&ma=no&datalen=250')
    sina = {r['day']:r for r in s if START <= r['day'] <= END}
    tencent = {r[0]:r for r in t if START <= r[0] <= END}
    assert sina.keys() == tencent.keys() and min(sina) == START and max(sina) == END
    rows = []
    for day in sorted(sina):
        x, y = sina[day], tencent[day]
        assert D(x['open']) == D(y[1]) and D(x['close']) == D(y[2]), (day,x,y)
        assert D(x['volume']) > 0 and D(x['high']) > D(x['low'])
        rows.append([day,code,x['open'],x['close'],x['volume']])
    print(code, len(rows), '个交易日，两源开收一致')
    return rows


if __name__ == '__main__':
    quotes = fetch('sh513050') + fetch('sh513180')
    with (HERE/'quotes.csv').open('w', newline='') as f:
        w = csv.writer(f,lineterminator='\n')
        w.writerow(['date','ticker','open','close','volume'])
        w.writerows(quotes)
