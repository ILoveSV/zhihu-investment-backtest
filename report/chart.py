"""Offline figure and source series for the opening-price comparison."""
import csv
from pathlib import Path
from itertools import accumulate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def load(name):
    with (ROOT/name).open(encoding='utf-8-sig',newline='') as src:
        return list(csv.DictReader(src))


def main():
    rows = load('audit/halts_nav.csv')
    revised = [r for r in rows if r['样本']=='ETF策略研究' and r['情景']=='strict' and r['成交价']=='open']
    old = load('baseline/allweather_2026-06-12_open_nav.csv')
    fixed = load('baseline/allweather_fixed_2026-06-12_open_nav.csv')
    dates = [r['日期'] for r in revised]
    assert dates == [r['date'] for r in old] == [r['date'] for r in fixed]
    assert len(dates)==len(set(dates))==134
    series = [[float(r['收盘净值']) for r in revised],
              [float(r['nav']) for r in old], [float(r['nav']) for r in fixed]]
    gains = [[100*(n-1) for n in s] for s in series]
    drawdowns = [[100*(n/p-1) for n,p in zip(s,list(accumulate([1.]+s,max))[1:])] for s in series]
    cash = [[100*float(row[field])/n for row,n in zip(rows,s)] for rows,field,s in
            [(revised,'现金',series[0]),(old,'cash',series[1])]]
    names = ['按公告修正','原包回放','首期持有']
    with (HERE/'etf_comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w = csv.writer(f,lineterminator='\n')
        w.writerow(['交易日']+[n+'收益%' for n in names]+[n+'回撤%' for n in names]+[n+'现金占比%' for n in names[:2]])
        for i,d in enumerate(dates):
            w.writerow([d]+[f'{s[i]:.6f}' for s in gains+drawdowns+cash])
    print('Mean cash %', [round(sum(c)/len(c),4) for c in cash])
    colors = ['#037569','#b95028','#526782']
    dashes = ['','8 5','2 5']
    elements = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 980 650" role="img" aria-labelledby="title desc">',
        '<title id="title">ETF策略研究开盘回放的累计收益与回撤</title>',
        '<desc id="desc">按公告跳过停牌委托后，开盘回放期末亏损15.23%，首期持有亏损15.61%，原包回放亏损17.16%。</desc>',
        '<rect width="980" height="650" rx="18" fill="#fafbf9"/>',
        '<g font-family="system-ui, PingFang SC, Microsoft YaHei, sans-serif" style="font-variant-numeric:tabular-nums">']
    def label(x,y,s,size=15,col='#475765',weight=400,anchor='start'):
        elements.append(f'<text x="{x}" y="{y}" fill="{col}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{s}</text>')
    def line(x,y,u,v,col='#dce4e4',width=1,dash=''):
        elements.append(f'<line x1="{x}" y1="{y}" x2="{u}" y2="{v}" stroke="{col}" stroke-width="{width}" stroke-dasharray="{dash or "none"}"/>')
    label(40,46,'ETF策略研究 · 停牌修正前后',26,'#172e3b',600)
    label(940,45,'2026.06.12 — 12.25  /  134 个交易日',16,anchor='end')
    for i,n in enumerate(names):
        x = 44+i*302
        line(x,85,x+32,85,colors[i],3,dashes[i])
        label(x+43,91,n,17,'#233b48')
        label(x+153,92,f'{gains[i][-1]:.2f}%',21,colors[i],600)
        label(x+43,118,f'最大回撤  {-min(drawdowns[i]):.2f}%',15)
    def xcoord(i):
        return round(98 + i*827/(len(dates)-1),2)
    for idx,(group,caption,top,height,lo,hi,step) in enumerate([
            (gains,'累计净收益',174,180,-20,10,5),
            (drawdowns,'相对历史高点的回撤',408,150,-25,0,5)]):
        label(40,top-18,caption,17,'#223b49',600)
        def ypos(value):
            return round(top+height*(hi-value)/(hi-lo),2)
        for t in range(lo,hi+1,step):
            y=ypos(t)
            label(84,y+5,f'{t}%',14,anchor='end')
            line(98,y,925,y,'#95a7b0' if t==0 else '#dae3e5')
        for k in [2,1,0]:
            assert min(group[k])>=lo and max(group[k])<=hi
            pts=' '.join(f'{xcoord(i)},{ypos(v)}' for i,v in enumerate(group[k]))
            elements.append(f'<polyline points="{pts}" fill="none" stroke="{colors[k]}" stroke-width="{2.7 if k==0 else 2.2}" stroke-linejoin="round" stroke-linecap="round" stroke-dasharray="{dashes[k] or "none"}"/>')
        for j,d in enumerate(dates):
            if j==0 or (d[5:7]!=dates[j-1][5:7] and d[5:7]!='12') or j==len(dates)-1:
                x=xcoord(j)
                line(x,top+height,x,top+height+5,'#9badb6')
                if idx==1:
                    label(x,585,d[5:].replace('-','/'),14,anchor='middle')
    line(40,601,940,601)
    label(42,631,'按下一交易日开盘模拟，单边万五。开市停牌的委托跳过，收盘按市价估值。',15)
    elements.append('</g></svg>')
    (HERE/'etf_comparison.svg').write_text('\n'.join(elements)+'\n',encoding='utf-8')


if __name__ == '__main__':
    main()
