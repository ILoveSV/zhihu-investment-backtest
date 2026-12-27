"""Read two Dot snapshots and report unique explicit links. No network access."""
import csv
import io
import re
import subprocess
import sys
import tarfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BEFORE = '905445696aeb284a5259f352b02d8b28081ef42a'
AFTER = '86ab31939495ed82e17dc146194f3647a2e307f2'


def read_snapshot(ref):
    if Path(ref).is_dir():
        return {p.name: p.read_text(encoding='utf8') for p in Path(ref).iterdir()
                if p.suffix in {'.md', '.json'}}
    root = subprocess.check_output(['git','rev-parse','--show-toplevel'],cwd=ROOT,text=True).strip()
    raw = subprocess.check_output(['git','archive',ref,'dot记录'],cwd=root)
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        return {Path(p.name).name: archive.extractfile(p).read().decode('utf8')
                for p in archive if p.isfile() and p.name.endswith(('.md', '.json'))}


def rows(source, prefix):
    return [[c.strip() for c in s.strip('|').split('|')] for s in source.splitlines()
            if s.startswith('| '+prefix)]


def progress(data):
    table = rows(data['知乎投资研究_历史回查进度.md'], '')[1:]
    by_name = {r[0]: r for r in table}
    assert len(by_name) == len(table)
    return by_name


def post_ids(data):
    source = '\n'.join(data.values())
    zh = r'https?://(?:(?:www|m|zhuanlan)\.)?zhihu\.com/'
    paths = {
        '知乎文章': zh+r'(?:p|tardis/bd/art|en/article)/(\d+)',
        '知乎回答': zh+r'(?:question/\d+/answer|(?:en/)?answer|tardis/bd/ans)/(\d+)',
        '知乎想法': zh+r'pin/(\d+)',
        '雪球帖': r'https?://(?:www\.)?xueqiu\.com/\d+/(\d+)',
        '财富号': r'https?://caifuhao\d*\.eastmoney\.com/news/(\d+)',
    }
    return {k: set(re.findall(pattern, source)) for k, pattern in paths.items()}


def white(current):
    with (ROOT/'followup/white/signals_f0ccc3f3.csv').open(encoding='utf-8-sig') as f:
        signals = {r['date']:r for r in csv.DictReader(f)
                   if r['next_session'] and r['tag'] != '?'}
    repairs = rows(current['白云飞_缺链仓位旁证.md'], '2026-')
    assert {d for d,r in signals.items() if not r['url']} == {r[0] for r in repairs}
    for d, tag, status, post in repairs:
        assert signals[d]['tag'] == ('-' if tag == '空仓' else tag)
        assert status == '一致' and re.search(r'\d\d:\d\d', post)[0] > '15:00'
        signals[d]['repair'] = re.search(r'https://zhuanlan\.zhihu\.com/p/\d+',post)[0]
    assert len(repairs) == len({r['repair'] for r in signals.values() if 'repair' in r}) == 20
    for start in ['2025-12-26','2026-06-12']:
        sample = [r for r in signals.values() if r['next_session'] >= start]
        before = sum(bool(r['url']) for r in sample)
        after = len({r['url'] or r['repair'] for r in sample})
        assert after == len(sample)
        print('白云飞',start,before,'→',after,'/',len(sample))




def other_checks(data):
    import json
    from decimal import Decimal as D
    p = json.loads(data['银行螺丝钉_养老金第67至94期.json'],parse_float=D)
    begin, end = p['起始既有证券份额'], p['账户后段快照']
    assert sorted(r['期号'] for r in p['记录'])==list(range(67,95))
    def inside(r):
        return begin['时点_北京时间']<r['正文日期_北京时间']<=end['截至_北京时间']
    buys = sum(sum(v for v in r['养老金当期列出的买入金额_元'].values() if v is not None)
               for r in p['记录'] if inside(r))
    sales = sum(r['图示卖出回收款_元'] for r in p['A500自报分批卖出'] if inside(r))
    delta = end['股票基金市值_元']-begin['股票基金市值_元']-buys+sales
    print('银行螺丝钉 窗内明列买入/回款/差额',buys,sales,delta)
    assert (buys,sales,delta)==(7888,D('872.80'),D('-64.10'))

    table = rows(data['望京博格_三账户周报与2026上半年卖出图.md'],'')
    both = [r for r in table if len(r)==9 and r[1].isdigit() and r[6].isdigit()]
    assert len(both)==9
    start, finish = [sum(D(r[i]) for r in both) for i in (7,8)]
    const = sum(D(r[8])/D(r[6])*D(r[1]) for r in both)
    print('望京博格 首尾/固定份额/固定份额变化%',start,finish,const,round((const/start-1)*100,2))
    assert finish-const == D('279837.60')

    top = data['TopView_雪球三组合调仓.md'].split('## 核心资产')[0]
    top_trades = [re.findall(r'(\d+(?:\.\d+)?)→(\d+(?:\.\d+)?)@',r[1])
                  for r in rows(top,'2026') if '→' in r[1]]
    sheep = rows(data['三羊开泰442_雪球经典与永久组合.md'].split('之后8次主动调仓')[1],'202')
    sheep_trades = [[(v.split('@')[0],'25') for v in r[1:]] for r in sheep if len(r)==5]
    for key, trades, n in [('TopView 全天候',top_trades,3),('三羊永久',sheep_trades,8)]:
        assert len(trades)==n and all(sum(D(b) for a,b in t)==100 for t in trades)
        values = [sum(abs(D(a)-D(b)) for a,b in t)/2 for t in trades]
        print(key, '建仓后调仓次数、各次及累计单边换手%', n, list(map(str,values)),sum(values))


def check(a,b):
    print('文件 旧/新/新增/改写/移除', len(a),len(b),len(b.keys()-a.keys()),
          sum(a[k]!=b[k] for k in a.keys() & b.keys()),len(a.keys()-b.keys()))
    u,v = progress(a),progress(b)
    changed = [k for k in v if v[k]!=u.get(k)]
    print('进度表 旧/新/新增/有变化',len(u),len(v),len(v.keys()-u.keys()),len(changed))
    print('待回查',*[sum('待回查' in r[-1] for r in x.values()) for x in (u,v)])
    print('前十行有变化',len(set(list(v)[:10]) & set(changed)))
    x,y = post_ids(a),post_ids(b)
    print('内容ID 旧/新/新增/移除')
    for k in x:
        print(k,len(x[k]),len(y[k]),len(y[k]-x[k]),len(x[k]-y[k]))
    print('新增合计',sum(len(y[k]-x[k]) for k in x))
    tea = rows(b['茶话股经_总仓位原链合并.md'],'')[1:]
    print('茶话新增链接',sum(len(z-x[k]) for k,z in post_ids({'t':'\n'.join(r[2] for r in tea)}).items()))
    etf = rows(b['ETF策略研究_早期缺口逐日索引.md'],'202')
    print('ETF策略研究',Counter(r[3] for r in etf if '2025-12-25'<=r[0]<='2026-06-10'))
    white(b)
    other_checks(b)


if __name__=='__main__':
    old, new = sys.argv[1:] or [BEFORE, AFTER]
    check(read_snapshot(old), read_snapshot(new))
