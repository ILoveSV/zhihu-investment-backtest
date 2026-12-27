"""Offline HKD simulations. Returns and drawdowns in percentage points."""
from pathlib import Path
import csv
from collections import defaultdict

HERE = Path(__file__).resolve().parent
T,B,J,M="hk00700","hk02800","hk09618","hk03690"
FIRST,SWITCH="2019-11-05","2025-05-09"
def read(name):
    with (HERE/name).open(encoding="utf8") as f:
        return list(csv.DictReader(f))

def prices(name):
    return {r["date"]:{k:float(v) for k,v in r.items() if k!="date" and v} for r in read(name)}

op,cl=prices("opens.csv"),prices("closes.csv")
days=sorted(cl)
assert len(days)==1759 and days[-1]=="2026-12-24"
assert cl[days[-1]][T]==359 and cl[days[-1]][B]==22.86
div=defaultdict(list)
for r in read("dividends.csv"):
    assert r["ex"] in cl and r["pay_vendor"]<=days[-1]
    div[r["ex"]].append((r["ticker"],float(r["per_share"]),r["currency"]))

def simulate(start,mode,bps,fx):
    # For historical scenarios the initial unit corresponds to 2,100 Tencent.
    weights={"tracker":{B:1},"old_weights":{T:.9875,J:.0125}}.get(mode,{T:1})
    cost=bps/10000
    shares=defaultdict(float,{k:w/op[start][k]/(1+cost) for k,w in weights.items()})
    cash=0
    peak,peak_day,dd,top,low=1,"initial",0,"",""
    window=[d for d in days if d>=start]
    for d in window:
        if d>start:
            for k,amount,ccy in div[d]:
                cash+=shares.get(k,0)*amount*(fx if ccy=="USD" else 1)
            # Untradeable claims marked at closing prices until delivery.
            if d=="2022-01-20" and shares.get(T):
                shares[J]+=shares[T]/21
            if d=="2023-01-05" and shares.get(T):
                shares[M]+=shares[T]/10
            if d==SWITCH and mode in ("sell_jd","sell_both"):
                sold=[J] if mode=="sell_jd" else [J,M]
                proceeds=sum(shares.pop(k)*op[d][k] for k in sold)*(1-cost)
                shares[T]+=proceeds/op[d][T]/(1+cost)
        nav=cash+sum(q*cl[d][k] for k,q in shares.items())
        if nav>peak: peak,peak_day=nav,d
        if nav/peak-1<dd: dd,top,low=nav/peak-1,peak_day,d
    return [start,days[-1],len(window),mode,bps,fx if J in weights or (start==FIRST and T in weights) else "",
            round((nav-1)*100,6),round(cash*100,6),round(100*dd,6),top,low]

def main():
    rows=[]
    for start in (SWITCH,"2025-12-29","2026-06-12"):
        for mode in ("tencent","tracker","old_weights"):
            for bps in (0,5,15):
                for fx in ([7.75,7.8,7.85] if mode=="old_weights" and start<"2026-04-08" else [7.8]):
                    rows.append(simulate(start,mode,bps,fx))
    for mode in ("hold_all","sell_jd","sell_both","tracker"):
        for fx in ([7.8] if mode=="tracker" else [7.75,7.8,7.85]):
            rows.append(simulate(FIRST,mode,5 if mode=="tracker" else 15,fx))
    with (HERE/"results.csv").open("w",newline="",encoding="utf8") as f:
        writer=csv.writer(f,lineterminator="\n")
        writer.writerow("start end sessions mode fee_bps assumed_usdhkd return_pct cash_pct_initial max_drawdown_pct peak trough".split())
        writer.writerows(rows)
    print("JD share at card prices, excluding MT and cash",100*131.4/(21*489+131.4))
    for d in ("2025-05-08",days[-1]):
        v=[cl[d][k]*n for k,n in [(T,2100),(J,100),(M,210)]]
        print(d,v,"MT share excl. cash",100*v[-1]/sum(v))
if __name__=="__main__":
    main()
