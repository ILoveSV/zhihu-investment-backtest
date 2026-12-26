"""Check the frozen Eastmoney extracts. --extract optionally rereads the 65 source pages."""
import argparse
import csv
import re
import subprocess
import time
from decimal import Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / 'baseline'
CACHE = HERE.parent / '.cache' / 'fhsp'
START, END = '2026-06-12', '2026-12-25'
OUT = HERE / 'fund_actions.csv'


def read(path):
    with path.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def inside(day):
    return START <= day <= END


def source(code):
    return f'https://fundf10.eastmoney.com/fhsp_{code[2:]}.html'


def extract(code):
    from bs4 import BeautifulSoup
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f'{code}.html'
    if not path.exists():
        time.sleep(.15)
        data = subprocess.check_output(['curl', '-fsSL', '--max-time', '12', source(code)])
        assert b'cfxq' in data and b'fhxq' in data
        path.write_bytes(data)
    doc = BeautifulSoup(path.read_text(encoding='utf-8'), 'html.parser')
    assert code[2:] in doc.title.text
    divs, splits = [], []
    for label, n, out in [('除息日', 5, divs), ('拆分折算日', 4, splits)]:
        table, = [t for t in doc.select('table') if label in t.get_text()]
        entries = table.select('tbody tr')
        assert entries
        for tr in entries:
            cells = [td.get_text(strip=True) for td in tr.select('td')]
            if len(cells) == 1 and '暂无' in cells[0]:
                continue
            assert len(cells) == n
            day = cells[2 if n == 5 else 1]
            assert re.fullmatch(r'\d{4}-\d{2}-\d{2}', day)
            if not inside(day):
                continue
            if n == 5:
                amount = re.fullmatch(r'每10份派现金([0-9.]+)元', cells[3]).group(1)
                out.append(f'{day}/{amount}/{cells[4]}')
            else:
                assert cells[2] == '份额分拆'
                out.append(f'{day}/{cells[3]}')
    return {'代码': code, '除息日/每10份元/发放日': ' | '.join(sorted(divs)),
            '拆分折算日/旧份额比新份额': ' | '.join(sorted(splits)), '来源': source(code)}


def verify(rows, codes, ledgers):
    assert [r['代码'] for r in rows] == codes and len(codes) == 65
    expected_divs = sorted((r['code'], r['ex'], D(r['cash']), r['pay'])
                           for r in read(BASE / 'cash_dividends.csv') if r['code'] in codes and inside(r['ex']))
    expected_splits = sorted((r['code'], r['date'], D(r['new_per_old']))
                             for r in read(BASE / 'splits.csv') if r['code'] in codes and inside(r['date']))
    divs, splits = [], []
    for row in rows:
        code = row['代码']
        assert row['来源'] == source(code)
        for token in filter(None, row['除息日/每10份元/发放日'].split(' | ')):
            ex, amount, pay = token.split('/')
            divs.append((code, ex, D(amount) / 10, pay))
        for token in filter(None, row['拆分折算日/旧份额比新份额'].split(' | ')):
            day, ratio = token.split('/')
            old, new = ratio.split(':')
            factor = D(new) / D(old)
            q = read(BASE / 'quotes' / f'{code}.csv')
            i, = [i for i, r in enumerate(q) if r['date'] == day]
            after = q[i + 1]
            corrected = D(after['open']) * factor / D(q[i]['close'])
            assert D('0.8') < corrected < D('1.2')
            splits.append((code, after['date'], factor))
    # 512400: payment to the broker on Sep 11, to holders on Sep 14.
    assert set(expected_divs) - set(divs) == {('sh512400', '2026-09-09', D('0.08'), '2026-09-11')}
    assert set(divs) - set(expected_divs) == {('sh512400', '2026-09-09', D('0.08'), '2026-09-14')}
    assert len(divs) == len(set(divs)) == len(expected_divs) == 6
    for orders in ledgers:
        relevant = [r for r in orders if r['ticker'] == 'sh512400' and r['date'] <= '2026-09-08']
        units = sum(D(r['units']) * (1 if r['side'] == 'buy' else -1) for r in relevant)
        assert abs(units) < D('1e-10')
        assert all(r['date'] <= '2026-08-19' for r in relevant)

    assert sorted(splits) == expected_splits, set(splits) ^ set(expected_splits)
    print(f'{len(codes)} 只基金，{len(divs)} 次分红，{len(splits)} 次分拆，512400 发放日差异 1 处，登记日无持仓')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--extract', action='store_true', help='从本地网页缓存或网络重建 CSV，依赖 bs4 和 curl')
    args = parser.parse_args()
    accounts = ['sany', 'white', 'allweather', 'sany_fixed', 'allweather_fixed', 'CSI300_ETF']
    orders = [read(BASE / f'{a}_{START}_{at}_orders.csv') for a in accounts for at in ('open', 'close')]
    symbols = sorted({r['ticker'] for book in orders for r in book})
    data = [extract(code) for code in symbols] if args.extract else read(OUT)
    verify(data, symbols, orders)
    if args.extract:
        with OUT.open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=data[0].keys(), lineterminator='\n')
            writer.writeheader()
            writer.writerows(data)
