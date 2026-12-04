"""Measure the two DFS suite constructors under identical timing boundaries."""
import csv
import random
import sys
import time
from pathlib import Path

from restart_dfs import restarted

repo, output = map(Path,sys.argv[1:3])
sys.path.insert(0,str(repo.resolve()/'code'))
from scheduling import fixture, sleep_orders

rows=[]
for n,c in [(2,1),(4,2),(8,3)]:
    for seed in range(50):
        _, graph = fixture(n)
        for repetition in range(3):
            methods=['dfs','restart']
            random.Random(17843+seed*3+repetition).shuffle(methods)
            for m in methods:
                start=time.perf_counter_ns()
                if m=='dfs':
                    suite=list(sleep_orders(graph,random.Random(seed),16))
                else:
                    suite,_=restarted(graph,seed,16,sleep_orders)
                elapsed=time.perf_counter_ns()-start
                assert len(suite)==16
                rows.append(dict(requests=n,capacity=c,seed=seed,repetition=repetition,
                                 method=m,generation_ms=elapsed/1e6))
with output.open('w',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
