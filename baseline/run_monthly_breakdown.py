"""Calendar-month attribution of the common-window follower replays."""
import csv
from collections import OrderedDict
names={'white':'宜昌白云飞','sany':'三羊开泰442','allweather':'ETF策略研究','CSI300_ETF':'沪深300ETF 510300'}
with open('同窗逐月收益.csv','w',newline='',encoding='utf-8-sig') as f:
    w=csv.writer(f); w.writerow(['策略','成交价','月份','基准净值日','期末净值日','收益%','较沪深300ETF差百分点','月份覆盖'])
    for fill in ('open','close'):
        data={}
        for n in names:
            with open(f'{n}_2026-06-12_{fill}_nav.csv',encoding='utf-8',newline='') as src:
                rows=list(csv.DictReader(src))
            last=OrderedDict((r['date'][:7],(r['date'],float(r['nav']))) for r in rows)
            prev_day,prev='起始资金',1.
            out={}
            for month,(day,value) in last.items():
                out[month]=(prev_day,day,100*(value/prev-1))
                prev_day,prev=day,value
            assert round(prev,12)==round(__import__('math').prod(1+r[2]/100 for r in out.values()),12)
            data[n]=out
        for n,months in data.items():
            for m,(start,end,r) in months.items():
                if n=='CSI300_ETF': b=0
                else:
                    s,e,rb=data['CSI300_ETF'][m]
                    assert (s,e)==(start,end)
                    b=r-rb
                w.writerow([names[n],fill,m,start,end,f'{r:.6f}',f'{b:.6f}','仅部分月' if m in ('2026-06','2026-12') else '完整月'])
