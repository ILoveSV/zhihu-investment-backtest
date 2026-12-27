"""Optional public ledger refresh. Requires requests and bs4. Run in a separate cache."""
import csv
import re
import sys
import time
from decimal import Decimal
from pathlib import Path

import requests
from bs4 import BeautifulSoup

URL = 'https://www.ycyflh.com/F2/z_detail_t2.aspx?id=2&page={}&txtkey='


def yuan(x):
    x = x.replace(',', '').strip()
    if '万' not in x:
        return Decimal(x)
    head, rest = x.lstrip('-').split('万')
    return (-1 if x.startswith('-') else 1) * (Decimal(head)*10000 + Decimal(rest or 0))


def main(folder, pages):
    folder.mkdir(parents=True, exist_ok=True)
    result = {}
    for page in range(1, pages + 1):
        f = folder / ('id%d' % page)
        if not f.exists():
            time.sleep(0.85)
            r = requests.get(URL.format(page), timeout=18)
            r.raise_for_status()
            if b'zc_toggle(' not in r.content:
                raise ValueError(f'No ledger rows at page {page}')
            f.write_bytes(r.content)
        soup = BeautifulSoup(f.read_bytes(), 'html.parser')
        for row in soup.select('tr[onclick^="zc_toggle"]'):
            d, total, nav, ret = [s.get_text(strip=True) for s in row.select('td')][:4]
            if not '2020-04-26' <= d <= '2026-12-25':
                continue
            details = row.find_next_sibling('tr').get_text(strip=True)
            pl = re.search(r'【当日盈亏】([^（(]+)', details)
            if not pl and d != '2020-04-26':
                raise ValueError((d, details[:60]))
            log = details.partition('【实盘日志】')[-1]
            flag = 'lots' if '持仓明细' in log else 'time' if re.search(r'\d{1,2}[:：]\d{2}', log) else 'other' if log else 'empty'
            values = [page, yuan(total), yuan(pl[1]) if pl else 0, Decimal(nav), ret.rstrip('%'), flag]
            if d in result:
                raise ValueError(f'Duplicate {d}, check page drift')
            result[d] = values
        if page % 10 == 0:
            print(page, len(result), flush=True)
    assert len(result) == 1618
    with (folder/'ledger.csv').open('w', newline='', encoding='utf8') as fout:
        w = csv.writer(fout, lineterminator='\n')
        w.writerow('date page assets_yuan pnl_yuan nav change_pct log_hint'.split())
        for d, v in sorted(result.items()):
            w.writerow([d, *v])


if __name__ == '__main__':
    main(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 81)
