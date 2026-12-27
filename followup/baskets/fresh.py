"""Restart with cash at the same time; do not import pre-window portfolio drift or dividends."""
from replay import CARDS, TOP, PERM, CLASSIC, days, events, measure, replay, write


def main():
    out=[]
    for label,entry in [('year','2025-12-26'),('common','2026-01-06'),('half','2026-06-12')]:
        for code in (TOP,PERM,CLASSIC):
            available=[(s,w) for s,w in CARDS[code] if s<entry]
            if not available:
                continue
            last=available[-1]
            plans={'hold':{entry:last},'cards':{entry:last},'calendar':{entry:last}}
            plans['cards'].update({d:v for d,v in events(code,'cards').items() if d>entry})
            for i,d in enumerate(days):
                if d>entry and d[5:7] in ('01','07') and d[:7]!=days[i-1][:7]:
                    plans['calendar'][d]=('calendar',last[1])
            for phase in ('open','close'):
                for mode in ('base','lot100'):
                    for key,schedule in plans.items():
                        start,hist,_,_=replay(code,key,phase,mode,schedule)
                        assert min(hist)==entry
                        metrics=measure(hist,start,entry)[0]
                        out.append([code,label,key,phase,mode,last[0],*metrics])
    write('fresh.csv','id window model fill variant last_known first last days return_pct mdd_pct gross_traded_pct fees_pct dividends_pct',out)
    print(len(out),'cash-start cases')


if __name__=='__main__':
    main()
