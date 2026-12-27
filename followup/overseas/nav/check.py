"""Compare exchange closes and final published NAV labels, never intraday signals."""
import csv
import json
from datetime import datetime
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
FIRST, LAST, END = '2024-11-28', '2026-12-24', '2026-12-25'
FUND = 'https://www.bosera.com/fund/'


def read(file):
    with (HERE/file).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def write(file, header, rows):
    with (HERE/file).open('w',newline='') as f:
        w = csv.writer(f,lineterminator='\n')
        w.writerow(header.split())
        for row in rows:
            w.writerow([round(x,8) if isinstance(x,float) else x for x in row])


def fetch(url, form='', ref=FUND+'513500.html'):
    time.sleep(.22)
    args = ['curl','-fsSL','--max-time','18','--retry','2','-e',ref,url]
    return subprocess.check_output(args+(['-d',form] if form else [])).decode()


def verify_online(frozen, baskets):
    # Compare against the frozen range. No backfilling from later releases.
    official, third = {}, {}
    for first, last in [(min(frozen),'2024-12-31'),('2025-01-01','2025-12-31'),('2026-01-01',LAST)]:
        for page in range(1,60):
            arg = f'pageNo={page}&pageSize=10&fundCode=513500&startDate={first}&endDate={last}'
            group = json.loads(fetch(FUND+'fundHisDetail.json',arg))['data']
            for row in group['resultList']:
                d = datetime.strptime(row['date'],'%Y%m%d').date().isoformat()
                assert d not in official and row['fundCode']=='513500'
                official[d] = float(row['netValuePer'])
            if page>=int(group['paginator']['total']):
                break
    for page in range(1,60):
        url = ('https://api.fund.eastmoney.com/f10/lsjz?fundCode=513500'
               f'&pageIndex={page}&pageSize=20&startDate={min(frozen)}&endDate={LAST}')
        result = json.loads(fetch(url,ref='https://fundf10.eastmoney.com/'))
        for row in result['Data']['LSJZList']:
            assert row['FSRQ'] not in third
            third[row['FSRQ']] = float(row['DWJZ'])
        if len(third) == result['TotalCount']:
            break
    assert official == third == frozen
    for r in baskets:
        assert r['source'] == FUND+'etfList.do?fundCode=513500&queryDate='+r['date']
        text = fetch(r['source'])
        dates = re.findall(r'(\d+年\d+月\d+日)\s*信息内容',text)
        assert [datetime.strptime(x,'%Y年%m月%d日').date().isoformat() for x in dates] == [
            r['nav_date'],r['date']]
        val = re.search(r'基金份额净值\(单位：元\)</th>\s*<td>￥([0-9.]+)',text)[1]
        assert val == r['unit_nav']


def main():
    a = read('net_values.csv')
    nav = {r['date']:float(r['bosera']) for r in a}
    labels = list(nav)
    pos = {d:i for i,d in enumerate(labels)}
    assert len(a)==len(labels)==507 and labels==sorted(labels) and labels[-1]==LAST
    assert all(r['bosera']==r['eastmoney'] and float(r['bosera'])>0 for r in a)
    prices = {r['date']:float(r['sh513500_close']) for r in read('../../baskets/prices.csv')
              if FIRST<=r['date']<=END}
    assert len(prices)==505 and list(prices)[:-1]==labels[3:] and list(prices)[-1]==END
    baskets=read('baskets.csv')
    assert len(baskets)==10
    assert all(float(r['unit_nav'])==nav[r['nav_date']] and r['date']>r['nav_date'] for r in baskets)
    if '--online' in sys.argv:
        verify_online(nav,baskets)
    sample = [r for r in baskets if r['date'] in prices]
    anchors = []
    for r in sample:
        d,k = r['date'],r['nav_date']
        same = 100*(prices[d]/nav[d]-1) if d in nav else ''
        anchors.append([d,prices[d],nav.get(d,''),same,k,nav[k],100*(prices[d]/nav[k]-1)])
    write('anchors.csv','date close same_date_nav gap_pct pcf_date pcf_nav pcf_gap_pct',anchors)
    def lagged(d,k):
        return nav[labels[pos[d]-k]]
    pairs = []
    for begin in (FIRST,'2025-12-25','2025-12-26','2026-06-11','2026-06-12'):
        for lag in (0,1,2):
            pr = 100*(prices[LAST]/prices[begin]-1)
            start,finish = lagged(begin,lag),lagged(LAST,lag)
            ur = 100*(finish/start-1)
            a,b = prices[begin]/start,prices[LAST]/finish
            assert abs((pr-ur)-(100+ur)*(b/a-1))<1e-9
            pairs.append([begin,LAST,lag,labels[pos[begin]-lag],labels[pos[LAST]-lag],
                          pr,ur,pr-ur,100*(a-1),100*(b-1)])
    write('windows.csv','start end lag nav_start nav_end close_pct nav_pct delta_pp start_gap_pct end_gap_pct',pairs)
    for lag in [1,2]:
        diff = [(abs(100*prices[d]*(1/nav[d]-1/lagged(d,lag))),d) for d in labels[3:]]
        peak,d = max(diff)
        print(lag,'mean |gap shift| pp',round(statistics.mean(x for x,d in diff),4),
              'maximum',round(peak,4),d,round(100*(prices[d]/nav[d]-1),4),
              round(100*(prices[d]/lagged(d,lag)-1),4))
    print('PASS 504 paired closes, 10 creation/redemption lists, 15 window comparisons')


if __name__=='__main__':
    main()
