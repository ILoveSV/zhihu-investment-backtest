"""Start a fresh 12-month account at each month open. Annual windows overlap."""
from replay import simulate, days, schedule, save
from statistics import median


def main():
    months=sorted({d[:7] for d in days if d>='2020-11-01'})
    rows=[]
    for a,b in zip(months,months[12:]):
        first=next(d for d in days if d.startswith(a))
        last=max(d for d in days if d[:7]<b)
        if first=='2024-10-08':
            first=days[days.index(first)+1]  # near-limit opening in both stocks
        for phase in ['open','close']:
            rs=[]
            for name in ['cards','etf','hold','equal']:
                r,_,_,_,_=simulate(first,name,phase,'base',end=last)
                rs.append(r[5])
            changes=sum(1 for t in schedule(first,'cards') if first<t<=last)
            rows.append([first,last,phase,changes,*rs,rs[0]-rs[1],rs[0]-rs[2],rs[0]-rs[3]])
    save('rolling.csv','entry end phase changes cards_pct etf_pct hold_pct equal_pct minus_etf_pp minus_hold_pp minus_equal_pp',rows)
    for phase in ['open','close']:
        cuts=[r for r in rows if r[2]==phase]
        print(phase,len(cuts),'with new cards',sum(r[3]>0 for r in cuts))
        for label,j in [('etf',8),('hold',9),('equal',10)]:
            delta=[r[j] for r in cuts if label!='hold' or r[3]>0]
            print(label,len(delta),sum(d>1e-8 for d in delta),round(median(delta),3),round(min(delta),3),round(max(delta),3))


if __name__=='__main__':
    main()
