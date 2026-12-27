"""Delay only later disclosures. Every test inherits exactly the same entry as its control."""
from replay import TOP, days, halts, events, replay, measure, write

def shifted(phase,jan,aug):
    out={}
    for n,(d,(s,w)) in enumerate(events(TOP,'cards').items()):
        step=(1 if n==0 else jan if n==1 else aug)
        i=days.index(d)+step-1
        while (days[i],'sh513500',phase) in halts or days[i]=='2026-02-02':
            i+=1
        # One target per day. When a suspension causes overlap use the latest available target.
        out[days[i]]=(s,w)
    return out


def trial(phase, schedule):
    start,hist,_,_=replay(TOP,'cards',phase,'base',schedule)
    return [measure(hist,start,b)[0][3] for b in [min(hist),'2025-12-26','2026-06-12']]


def main():
    output=[]
    for phase in ('open','close'):
        hold=trial(phase,events(TOP,'hold'))
        for jan in (1,2,3,5,10,20):
            for aug in (1,2,3,5,10,20):
                schedule=shifted(phase,jan,aug)
                perf=trial(phase,schedule)
                output.append([phase,jan,aug,' '.join(schedule.keys()),*perf,*[x-y for x,y in zip(perf,hold)]])
        for scenario in ('full','year','half'):
            i=4+['full','year','half'].index(scenario)
            rs=[r for r in output if r[0]==phase]
            print(phase,scenario,'return range',round(min(r[i] for r in rs),3),round(max(r[i] for r in rs),3),
                  'minimum gain vs hold',round(min(r[i+3] for r in rs),3))
    write('delays.csv','phase jan_lag aug_lag executed full_pct year_pct half_pct full_minus_hold_pp year_minus_hold_pp half_minus_hold_pp',output)


if __name__=='__main__':
    main()
