"""Author's S&P 500 retirement illustration only, using a CNY-listed proxy."""
import csv
from itertools import product
from replay_model import cal, run
with open('chen_retirement_proxy.csv','w',newline='',encoding='utf-8') as f:
    w=csv.DictWriter(f,fieldnames=['start','end','fill','buy_fee_bp','instrument','return_pct','mdd_pct','trades'],extrasaction='ignore')
    w.writeheader()
    for start,fill in product(('2025-12-26','2026-06-12'),('open','close')):
        r=run({cal[cal.index(start)-1]:{'sh513500':1}},start,fee=.0005,period=fill)
        assert r['trades']==1,r
        w.writerow(dict(fill=fill,buy_fee_bp=5,instrument='sh513500',**r))
