"""Compare already replayed net daily asset values on the shared half-year window."""
import csv
from pathlib import Path

start,end = '2026-06-12','2026-12-25'
labels={'white':'宜昌白云飞','sany':'三羊开泰442','allweather':'ETF策略研究','sany_fixed':'三羊固定配比对照','allweather_fixed':'ETF策略研究初始组合对照','CSI300_ETF':'沪深300ETF 510300'}
def stats(name,fill):
    path=Path(f'{name}_{start}_{fill}_nav.csv')
    with path.open(newline='',encoding='utf-8') as f:
        rows=[(r['date'],float(r['nav'])) for r in csv.DictReader(f)]
    dates=[d for d,_ in rows]
    assert dates==sorted(set(dates)) and dates[0]==start and dates[-1]==end
    high,peak,dd,pair=1.0,dates[0],0.0,('','')
    for d,n in rows:
        if n>high: high,peak=n,d
        loss=1-n/high
        if loss>dd: dd,pair=loss,(peak,d)
    return dates,(rows[-1][1]-1)*100,dd*100,pair
with open('同窗基准与回撤.csv','w',newline='',encoding='utf-8-sig') as f:
    writer=csv.writer(f)
    writer.writerow(['样本','成交价','起始日','结束日','净值日数','收益%','最大回撤%','回撤峰日','回撤谷日','较沪深300ETF收益差百分点','相同资产对照','较相同资产对照收益差百分点'])
    for fill in ('open','close'):
        data={n:stats(n,fill) for n in labels}
        dates,b,*_=data['CSI300_ETF']
        for n,(d,r,dd,pair) in data.items():
            assert d==dates
            control={'sany':'sany_fixed','allweather':'allweather_fixed'}.get(n)
            writer.writerow([labels[n],fill,start,end,len(d),f'{r:.6f}',f'{dd:.6f}',*pair,f'{r-b:.6f}',labels[control] if control else '',f'{r-data[control][1]:.6f}' if control else ''])
