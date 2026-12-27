"""Turn verified daily NAVs into an offline SVG for the repository."""
import csv
from pathlib import Path
from xml.etree import ElementTree as ET

base=Path(__file__).resolve().parent
with (base/'daily.csv').open() as f:
    data=[r for r in csv.DictReader(f) if r['ZH3487590_cards']]
dates=[r['date'] for r in data]
assert dates[0]=='2025-07-01' and dates[-1]=='2026-12-25'
def values(k):
    return [100*(float(r['ZH3487590_'+k])-1) for r in data]
active,hold=values('cards'),values('hold')
gap=[a-b for a,b in zip(active,hold)]
ink,sub,teal,orange,rule='#112e41','#476275','#00766b','#be5a21','#dce6e9'
svg=['<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="660" viewBox="0 0 1100 660">',
     '<title>TopView_ 全天候，按卡片次日开盘模拟和持有不动的累计收益</title>',
     '<rect width="1100" height="660" fill="#fbfcfd"/>',
     '<g font-family="Arial, PingFang SC, Microsoft YaHei, sans-serif">']
def txt(x,y,msg,size=16,color=ink,bold=400,anchor='start'):
    svg.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" font-weight="{bold}" fill="{color}">{msg}</text>')
def line(x,y,x2,y2,color=rule,w=1,dash='none'):
    svg.append(f'<path stroke="{color}" stroke-width="{w}" stroke-dasharray="{dash}" d="M{x},{y} L{x2},{y2}"/>')
def x(i):
    return round(80+i*902/(len(data)-1),2)
def series(v,bottom,scale,color,width,shade=False):
    pts=' '.join(f'{x(i)},{bottom-p*scale:.2f}' for i,p in enumerate(v))
    if shade:
        svg.append(f'<polygon points="80,{bottom} {pts} 982,{bottom}" fill="{color}" fill-opacity=".12"/>')
    svg.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linejoin="round"/>')
    y=bottom-v[-1]*scale
    svg.append(f'<circle cx="982" cy="{y}" r="4" fill="{color}"/>')
    txt(995,y+6,f'{v[-1]:+.2f}'+('' if shade else '%'),18,color,700)
txt(36,47,'TopView_ 全天候  ·  调仓与持有的差距从何时拉开？',27,ink,700)
txt(36,79,'雪球模拟组合  ZH3487590     /     2025.07.01 — 2026.12.25     /     单边万五，按收盘计价',16,sub)
for left,color,label in [(80,teal,'按卡片次日开盘调仓'),(315,orange,'初始五只 ETF 持有不动')]:
    line(left,113,left+30,113,color,4)
    txt(left+40,119,label,16,color,600)
for val in range(0,26,5):
    y=389-val*9
    line(80,y,982,y)
    txt(66,y+5,str(val)+'%',14,sub,400,'end')
for val in (0,5,10):
    y=562-val*9
    line(80,y,982,y)
    txt(66,y+5,str(val),14,sub,400,'end')
txt(80,444,'累计收益差（百分点）',17,ink,600)
for d,label in [('2026-01-30','1 月 30 日  降黄金仓位'),('2026-08-25','8 月 25–26 日  换入红利低波')]:
    pos=x(dates.index(d))
    for y1,y2 in ((158,389),(464,570)):
        line(pos,y1,pos,y2,'#778e9b',1.2,'5 4')
    txt(pos,148,label,15,sub,500,'middle')
series(hold,389,9,orange,2.35)
series(active,389,9,teal,2.65)
series(gap,562,9,teal,2.35,True)
for month in ('2025-07','2025-10','2026-01','2026-04','2026-07','2026-10','2026-12'):
    index=next(i for i,d in enumerate(dates) if d.startswith(month))
    txt(x(index),597,month,14,sub,400,'middle')
txt(36,637,'两组采用相同初始配置，分红计入资产。共 364 个交易日，收益未年化。仅回放可见模拟调仓。',15,sub)
svg.append('</g></svg>')
output='\n'.join(svg)+'\n'
ET.fromstring(output)
(base/'topview.svg').write_text(output,encoding='utf8')
