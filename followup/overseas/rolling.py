"""Event-time variation for 242-session holding periods. No ex-post trade signal."""
from replay import q,days,halt,nav,ALLOCS,U,A,H,C,DIV,save
from statistics import median


def main():
    rows=[]
    skipped=[]
    for i in range(1,len(days)-241):
        d,t=days[i],days[i+241]
        universe=[U,A,H,C]
        px=lambda s,k:float(q[s][k+'_close'])
        if any((k,d,'close') in halt or abs(px(d,k)/px(days[i-1],k)-1)>=.099 for k in universe):
            skipped.append(d)
            continue
        cash=sum(x for day,x in DIV.items() if d<day<=t)
        gross={k:(px(t,k)+(cash if k==A else 0))/px(d,k) for k in universe}
        def perf(name):
            return sum(gross[k]*v for k,v in ALLOCS[name].items())/1.0005-100
        basket=perf('proxy')
        tilt=perf('domestic_tilt')
        diff=(gross[U]-nav[t]/nav[d])*60/1.0005 if t in nav else None
        assert abs((basket-tilt)-(gross[U]-gross[A])*30/1.0005)<1e-8
        rows.append([d,t,basket,tilt,perf('a_only'),basket-tilt,diff,
                     basket-diff if diff is not None else None])
    save('rolling.csv','entry end proxy_pct domestic_tilt_pct a_only_pct vs_tilt_pp nav_effect_pp nav_substitution_pct',rows)
    print(len(rows),'overlapping windows; excluded',skipped)
    print('relative to tilt',sum(r[5]>0 for r in rows),min(r[5] for r in rows),median(r[5] for r in rows),max(r[5] for r in rows))
    print('absolute gain',sum(r[2]>0 for r in rows),'vs A-only',sum(r[2]>r[4] for r in rows))
    print('different sign on NAV substitution',sum(r[2]*r[7]<0 for r in rows if r[7] is not None))
    print(rows[0],rows[-1])


if __name__=='__main__':
    main()
