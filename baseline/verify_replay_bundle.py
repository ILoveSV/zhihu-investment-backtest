"""Verify a local archive without modifying its published reference tables."""
import csv, math, subprocess, sys, tempfile, zipfile
from io import StringIO
from pathlib import Path
archive=Path(sys.argv[1] if len(sys.argv)>1 else '知乎答主回测_复算材料.zip').resolve()
scripts=('run_audit.py','run_common_comparison.py','run_monthly_breakdown.py','run_fulai_style.py','check_wangjing_weekly.py')
exact=('同窗基准与回撤.csv','同窗逐月收益.csv','fulai_style_results.csv')
with tempfile.TemporaryDirectory() as temp, zipfile.ZipFile(archive) as z:
    root=Path(temp)
    for n in z.namelist():
        p=(root/n).resolve()
        if root.resolve() not in p.parents:
            raise ValueError(n)
    z.extractall(root)
    for script in scripts:
        subprocess.run([sys.executable,script],cwd=root,check=True,capture_output=True)
        print('PASS',script)
    for n in exact:
        assert (root/n).read_bytes()==z.read(n),n
    n='audit_results.csv'
    aa=list(csv.DictReader(StringIO(z.read(n).decode('utf-8'))))
    with (root/n).open() as f: bb=list(csv.DictReader(f))
    assert len(aa)==len(bb)==72
    keys=('account','start','end','price','trades')
    numeric=('fee_bp','return_pct','mdd_pct','turnover_pct')
    for a,b in zip(aa,bb):
        for k in keys: assert a[k]==b[k],(k,a,b)
        for k in numeric: assert math.isclose(float(a[k]),float(b[k]),abs_tol=1e-9,rel_tol=0),(k,a,b)
    print('PASS 72 reference rows, tolerance 1e-9; three formatted tables byte-identical')
