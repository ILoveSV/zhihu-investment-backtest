"""Verify the frozen snapshot and replay results in temporary directories."""
import argparse
import csv
import hashlib
import math
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE = ROOT/'baseline'
EXTRA = {
    'run_renshen_entry.py':['renshen_entry_results.csv','renshen_rolling_results.csv'],
    'run_ao_cross.py':['ao_ma_illustration.csv','quantide_llt_results.csv'],
    'run_beileye_hold.py':['beileye_hold_results.csv'],
    'run_zhang_momentum.py':['zhang_momentum_results.csv'],
}
TABLES = {
    'run_allweather.py':['allweather_sources.csv','allweather_weights.csv'],
    'run_bank_valuation.py':['bank_valuation_results.csv'],
    'run_lige_value.py':['lige_value_results.csv'],
    'run_high_method.py':['high_method_results.csv'],
    'run_f_rebalance.py':['f_rebalance_results.csv'],
    'run_shen_core.py':['shen_core_results.csv'],
    'run_fulai_rolling.py':['fulai_rolling.csv'],
    'run_laoguan_thesis.py':['laoguan_thesis_results.csv'],
    'run_chen_retirement.py':['chen_retirement_proxy.csv'],
    'run_xue_allocation.py':['xue_allocation_proxy.csv'],
}


def run(directory,*args,quiet=False):
    env = dict(os.environ,PYTHONHASHSEED='0',PYTHONUTF8='1')
    subprocess.run([sys.executable,'-B',*args],cwd=directory,env=env,check=True,
                   stdout=subprocess.DEVNULL if quiet else None)


def assert_table_equal(expected, produced):
    def rows(path):
        with path.open(encoding='utf-8-sig',newline='') as f:
            return list(csv.reader(f))
    a,b = rows(expected),rows(produced)
    assert a[0] == b[0] and len(a)==len(b)>1, expected
    for i,(old,new) in enumerate(zip(a[1:],b[1:]),2):
        assert len(old)==len(new)==len(a[0])
        for field,x,y in zip(a[0],old,new):
            if x==y:
                continue
            if x.isdigit() and y.isdigit():
                raise AssertionError((expected,i,field,x,y))
            assert math.isclose(float(x),float(y),rel_tol=0.,abs_tol=1e-9), (expected,i,field,x,y)
    return len(a)-1


def verify_archive(temp, extended):
    archive = temp/'baseline.zip'
    lines = (ROOT/'baseline.sha256').read_text(encoding='utf8').splitlines()
    with zipfile.ZipFile(archive,'w') as out:
        for line in lines:
            digest, name = line.split('  ',1)
            path = ROOT/name
            assert BASE in path.resolve().parents and hashlib.sha256(path.read_bytes()).hexdigest()==digest, name
            out.write(path,path.relative_to(BASE))
    assert len(lines)==244
    print('PASS baseline.sha256',len(lines),flush=True)
    run(temp, str(BASE/'verify_replay_bundle.py'), str(archive))
    work = temp/'baseline'
    with zipfile.ZipFile(archive) as z:
        z.extractall(work)
    jobs = {**TABLES,**(EXTRA if extended else {})}
    total = 0
    for script,names in jobs.items():
        for name in names:
            (work/name).unlink()
        run(work,script,quiet=True)
        for name in names:
            total += assert_table_equal(BASE/name,work/name)
    print(f'PASS {len(jobs)} additional scripts, {total} rows',flush=True)


def verify_additions(temp):
    for name in ['audit','lots','coverage','signals','report','actions']:
        dest = temp/name
        dest.mkdir()
        for item in (ROOT/name).iterdir():
            if item.is_file() and item.suffix in ['.py','.csv','.psv'] and not item.name.startswith('_'):
                shutil.copyfile(item,dest/item.name)
    expected = [
        'audit/signals.csv','audit/scenarios.csv','audit/events.csv',
        'audit/halts_results.csv','audit/halts_conflicts.csv','audit/halts_orders.csv',
        'audit/halts_nav.csv','audit/halts_blocked.csv',
        'lots/summary.csv','lots/summary_audited.csv',
        'signals/crossings.csv','signals/paths.csv','signals/rotation.csv',
        'report/etf_comparison.csv','report/fees.csv','report/monthly.csv',
    ]
    for item in expected:
        (temp/item).unlink()
    run(temp,'coverage/build.py','--check')
    run(temp,'audit/check.py')
    run(temp,'audit/recheck_halts.py')
    run(temp,'actions/check.py')
    run(temp,'lots/replay.py',quiet=True)
    run(temp,'lots/replay.py','--audited-halts',quiet=True)
    run(temp,'lots/test_replay.py')
    run(temp,'signals/replay.py')
    run(temp,'report/chart.py')
    run(temp,'report/compare.py')
    for item in expected:
        assert_table_equal(ROOT/item,temp/item)
    assert (ROOT/'report/etf_comparison.svg').read_bytes()==(temp/'report/etf_comparison.svg').read_bytes()
    def read(name):
        with (temp/name).open(encoding='utf-8-sig',newline='') as src:
            return list(csv.DictReader(src))
    assert len(read('audit/halts_conflicts.csv')) == 79
    keys = lambda day: (day['date'],day['ticker'],day['phase'])
    docs = {keys(r) for r in read('audit/halts.csv')}
    sany = read('coverage/sany_halts.csv')
    assert len(sany)==7 and {keys(r) for r in sany} <= docs
    print('PASS additional evidence and simulations')


def verify_top_ten(temp):
    """Regenerate all outputs from frozen prices and evidence, without an online fetch."""
    outputs = {
        'alpha': ['scenarios', 'orders'],
        'beta': ['results', 'orders', 'daily'],
        'gamma': ['monthly', 'quarter', 'shen', 'signals', 'orders'],
        'tea': ['levels', 'orders', 'results', 'daily'],
        'bank': ['signals', 'results', 'orders'],
        'sector': ['attribution', 'daily', 'positions', 'results'],
    }
    verified = 0
    for group, tables in outputs.items():
        rel = Path('top10') / group
        dest = temp / rel
        dest.mkdir(parents=True)
        for item in (ROOT / rel).iterdir():
            if item.suffix in ('.csv', '.py') and item.stem not in tables:
                shutil.copyfile(item, dest / item.name)
        run(temp, str(rel / 'replay.py'))
        for extra in ('check.py', 'test_replay.py'):
            if (dest / extra).exists():
                run(temp, str(rel / extra))
        for name in tables:
            sheet = rel / (name+'.csv')
            verified += assert_table_equal(ROOT / sheet, temp / sheet)

    def rows(path):
        with (temp / 'top10' / path).open(encoding='utf-8-sig', newline='') as f:
            return list(csv.DictReader(f))
    # Independent monthly purchase engines use the same notional exposure.
    ref = {(r['start'], r['fill']):r for r in rows('alpha/scenarios.csv')
           if r['model']=='target' and r['trigger']=='none'}
    other = {(r['起始日'],r['成交价']):r for r in rows('gamma/monthly.csv') if r['方案']=='固定2000'}
    assert ref.keys() == other.keys() and len(ref)==4
    for pair in ref:
        for x,y in [('return_pct','净收益率_pct'),('mdd_pct','最大回撤_pct')]:
            assert abs(float(ref[pair][x])-float(other[pair][y])) < 2e-6
    assert sum(len(rows(file)) for file in ('alpha/scenarios.csv','beta/results.csv',
               'gamma/monthly.csv','gamma/quarter.csv','gamma/shen.csv',
               'tea/results.csv','bank/results.csv','sector/results.csv')) == 304
    print(f'PASS top 10, 304 scenarios incl controls, {verified} data rows')


def verify_followup(temp):
    """Never use regenerated outputs as inputs. Dot's live Markdown can keep growing."""
    jobs = {
        'terms': ('replay', 'checks monthly signals bridge dates shen starts'),
        'valuation': ('replay', 'percentiles events results orders daily'),
        'limits': ('check', 'limits limit_events calendars calendar_ranges calendar_events'),
        'bank': ('replay', 'results orders comparison dates'),
        'gree': ('replay', 'horizons levels earnings'),
        'tea': ('replay', 'results orders grid'),
        'white': ('check', 'scenarios single four_cases four_effects nov23'),
        'ning': ('replay', 'dates summary attribution omit'),
        'exposure': ('replay', 'results weights daily'),
        'rotation': ('check', 'filters gaps intervals signals'),
    }
    count = verified = 0
    for group, (script, output) in jobs.items():
        rel = Path('followup') / group
        dest = temp / rel
        dest.mkdir(parents=True)
        tables = output.split()
        for item in (ROOT / rel).iterdir():
            if item.suffix in ('.csv', '.py') and item.stem not in tables:
                shutil.copyfile(item, dest / item.name)
        run(temp, str(rel / (script+'.py')), quiet=True)
        for name in tables:
            sheet = rel / (name+'.csv')
            verified += assert_table_equal(ROOT / sheet, temp / sheet)
            count += 1
    print(f'PASS Dot follow-up, {len(jobs)} groups, {count} tables, {verified} rows')


def verify_attribution(temp):
    rel = Path('attribution')
    dest = temp/rel
    (dest/'history').mkdir(parents=True)
    for item in ('replay.py', 'history/replay.py', 'history/prices.csv'):
        shutil.copyfile(ROOT/rel/item, dest/item)
    run(temp, str(rel/'replay.py'))
    run(temp, str(rel/'history/replay.py'), quiet=True)
    names = ('allocation', 'costs', 'holdings', 'market', 'purchases', 'history/results')
    total = sum(assert_table_equal(ROOT/rel/(n+'.csv'), dest/(n+'.csv')) for n in names)
    assert total == 218
    print(f'PASS attribution, {len(names)} tables, {total} rows')


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Please run with assertions enabled')
    parser = argparse.ArgumentParser()
    parser.add_argument('--extended',action='store_true',help='Also check the original pandas-based tables')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as name:
        root = Path(name)
        verify_archive(root,args.extended)
        verify_additions(root)
        verify_top_ten(root)
        verify_followup(root)
        verify_attribution(root)
