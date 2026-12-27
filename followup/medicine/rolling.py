"""Vary the start and end dates without extending the disclosure back in time."""
from statistics import median
from replay import CODES,WEIGHTS,days,quotes,divs,write,run

def main():
    rows=[]
    for phase in ['open','close']:
        for count in (134,242):
            windows=[]
            for left in range(1,len(days)-count+1):
                first,last=days[left],days[left+count-1]
                values=[]
                for k in CODES:
                    entry=float(quotes[first][k+'_'+phase])
                    prior=float(quotes[days[left-1]][k+'_close'])-divs.get((k,first),0.)
                    if entry/prior-1>=.099:
                        break
                    cash=sum(amount for (code,d),amount in divs.items() if k==code and first<d<=last)
                    values.append((float(quotes[last][k+'_close'])+cash)/entry/(1+.0005))
                if len(values)<3:
                    continue
                def result(key):
                    w=WEIGHTS[key]
                    return 100*(sum(x*y for x,y in zip(values,w))/sum(w)-1)
                ret=result('card')
                windows.append((first,last,ret,ret-result('old'),ret-result('equal_two'),ret-result('wuxi')))
                if last==days[-1]:
                    expected=run(first,phase,'card','base')[0][0]
                    assert abs(expected-ret)<1e-7
            for i,ref in enumerate(['cash','old','equal_two','wuxi'],2):
                vals=[r[i] for r in windows]
                worst=min(windows,key=lambda r:r[i])
                rows.append([phase,count,ref,len(days)-count,len(vals),sum(v>0 for v in vals),
                             min(vals),median(vals),max(vals),*worst[:2]])
    write('rolling.csv','phase sessions reference possible kept better min_delta_pp median_delta_pp max_delta_pp worst_start worst_end',rows)


if __name__=='__main__':
    main()
