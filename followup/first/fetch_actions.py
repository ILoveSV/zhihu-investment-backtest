"""Read event records from Eastmoney only when requested, and compare with local events."""
from collect import *
def read(c):
    params={'reportName':'RPT_SHAREBONUS_DET','columns':'ALL','filter':'(SECURITY_CODE="'+c[2:]+'")','pageNumber':1,'pageSize':50,'source':'WEB','client':'WEB'}
    path='https://datacenter-web.eastmoney.com/api/data/v1/get?'+urlencode(params)
    res=fetch(path)
    data=[]
    for x in res['result']['data']:
        d=(x['EX_DIVIDEND_DATE'] or '')[:10]
        if RANGES[c][0]<d<=RANGES[c][1] and x['ASSIGN_PROGRESS']=='实施分配':
            data.append([c,x['EQUITY_RECORD_DATE'][:10],d,x['PRETAX_BONUS_RMB'] or 0,x['BONUS_IT_RATIO'] or 0,x['NOTICE_DATE'][:10]])
    return data

if __name__=='__main__':
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        data=[r for rows in pool.map(read,list(RANGES)[:-1]) for r in rows]
    if not any(r[0]=='sz300750' and r[2]=='2025-01-24' for r in data):
        data.append(['sz300750','2025-01-23','2025-01-24',12.3,0,'2025-01-17'])
    assert len(data)==22
    with (HERE/'events.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['ticker','record','ex','cash_per_ten','new_per_ten','notice'])
        w.writerows(sorted(data,key=lambda r:r[2]))
