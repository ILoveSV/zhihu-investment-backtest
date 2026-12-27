"""Optional second-source audit. Network required only to refresh the snapshots."""
from fetch import *
TENCENT='https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={},day,{},{},640,'
HISTORY='https://money.finance.sina.com.cn/corp/go.php/vISSUE_ShareBonus/stockid/{}.phtml'
def read(name):
    with (HERE/name).open() as f:return list(csv.DictReader(f))

daily={c:{} for c in CODES}
for f in ['initial.csv','basket.csv']:
    for row in read(f):
        for c in CODES:
            if row.get(c+'_open'):daily[c][row['day']]=tuple(D(row[c+'_'+k]) for k in ('open','close'))
events=read('events.csv')

def audit(c):
    a,b=RANGES[c]
    ranges=[(a,b)] if c!=BANK else [(a,'2016-12-31'),('2017-01-01',b)]
    other={}
    for lo,hi in ranges:
        with urlopen(TENCENT.format(c,lo,hi),timeout=10) as f:
            rows=json.loads(f.read())['data'][c]['day']
        other.update({d:(D(o),D(cl)) for d,o,cl,*_ in rows if lo<=d<=hi})
    matches=sorted(daily[c].keys()&other.keys())
    diff=[(d,c,*daily[c][d],*other[d]) for d in matches if daily[c][d]!=other[d]]
    with urlopen(HISTORY.format(c[2:]),timeout=10) as f:x=f.read().decode('gb18030','ignore')
    bonus=[re.sub(r'<.*?>',' ',s).split() for s in re.findall('<tr.*?</tr>',x,re.S) if '实施' in s]
    assert bonus,c
    extracted=sorted((r[5],r[6],(D(r[1])+D(r[2]))/10,D(r[3])/10) for r in bonus if a<=r[5]<=b)
    expected=sorted((r['ex'],r['record'],D(r['stock']),D(r['dividend'])) for r in events if r['code']==c)
    assert extracted==expected,(c,extracted,expected)
    return [c,a,b,len(daily[c]),len(other),len(matches),len(diff),len(expected)],diff

if __name__=='__main__':
    with ThreadPoolExecutor(3) as pool:out=list(pool.map(audit,CODES))
    save('audit.csv',[['code','from','to','sina','tencent','matched','price_diff','verified_events'],*[r for r,d in out]])
    save('diff.csv',[['day','code','open','close','tencent_open','tencent_close'],*[v for r,d in out for v in d]])
