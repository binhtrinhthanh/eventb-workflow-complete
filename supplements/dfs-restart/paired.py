"""Aggregate paired wins and losses by fixture and mutant."""
import csv
import sys
from collections import defaultdict
from pathlib import Path

folder = Path(sys.argv[1])
rows = list(csv.DictReader((folder / 'trial_first_detection.csv').open()))
key = lambda r: (r['requests'], r['capacity'], r['seed'], r['mutant'])
original = {key(r): r for r in rows if r['method'] == 'canonical_independence'}
groups = defaultdict(lambda: [0, 0, 0])
for r in rows:
    if r['method'] != 'dfs_restart':
        continue
    a = original[key(r)]
    for scope in [(r['requests'],r['capacity'],r['mutant']), (r['requests'],r['capacity'],'all'), ('all','all','all')]:
        for b in (1,2,4,8,16):
            for mode in ('conformance','audit','combined'):
                x = bool(a[mode]) and int(a[mode]) <= b
                y = bool(r[mode]) and int(r[mode]) <= b
                g = groups[(*scope,b,mode)]
                g[0] += 1
                g[1] += y and not x
                g[2] += x and not y
with (folder/'paired_dfs.csv').open('w',newline='') as f:
    out=csv.writer(f)
    out.writerow(('requests','capacity','mutant','budget','mode','qualified','restart_only','original_only'))
    for group, values in sorted(groups.items()):
        out.writerow((*group,*values))
