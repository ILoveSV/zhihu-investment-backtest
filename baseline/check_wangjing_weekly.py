from decimal import Decimal as D
from csv import DictReader
from math import prod
with open('wangjing_weekly_checksum.csv',encoding='utf8') as f:
    r=list(DictReader(f))
assert len(r)==9 and all(x['units_369']==x['units_370'] for x in r)
a,b=[sum(int(x[f'units_{p}'])*D(x[f'price_{p}']) for x in r) for p in (369,370)]
broker_delta=D('-375130.99')-D('-500774.49')
assert (a,b,b-a)==(D('2015488.70'),D('2141132.20'),broker_delta)
print(a,b,b-a,(b/a-1)*100)
annual=[10.20,16.20,-12.20,45.40,53.50,8.40,-14.50,-6.80,9.30,34.94]
multiple=prod(1+r/100 for r in annual)
print('charted returns',100*(multiple-1),'annualized 9y and 115mo',*(100*(multiple**(1/y)-1) for y in (9,115/12)))
