"""Compare DFS suite traversal with DFS restarts on the frozen workflow fixture."""
import argparse
import csv
import hashlib
import itertools
import json
import platform
import random
import sqlite3
import statistics
import subprocess
import sys
import time
from pathlib import Path

METHODS = ('canonical_independence', 'dfs_restart', 'model_conflicts', 'random')
MODES = ('conformance', 'audit', 'combined')
ATTEMPT_MULTIPLIER = 8


def common_prefix(orders):
    return next((i for i, hooks in enumerate(zip(*orders)) if len(set(hooks)) > 1),
                len(orders[0]))


def restarted(graph, seed, budget, sleep_orders):
    rng = random.Random(seed)
    orders, seen = [], set()
    for attempt in range(1, ATTEMPT_MULTIPLIER * budget + 1):
        order = tuple(next(sleep_orders(graph, rng, 1)))
        if order in seen:
            continue
        seen.add(order)
        orders.append(order)
        if len(orders) == budget:
            return orders, attempt
    return orders, attempt


def save_csv(path, rows):
    with path.open('w', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('repository', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    repo = args.repository.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    sys.path[:0] = [str(repo / 'code'), str(repo / 'scripts/supplemental')]
    from ablation_review import replay
    from analyse import eligible
    from eventb import Model
    from scheduling import build_suite, fixture, sleep_orders

    plan = json.loads((repo / 'plan.json').read_text())
    budget = max(plan['budgets'])
    model_path = repo / 'model/SharedWorkflow/Resource.bum'
    model = Model(model_path)
    archived = json.loads((repo / 'results/supplemental/ablation.json').read_text())
    archive = {(r['requests'],r['capacity'],r['seed'],r['method'],r['mutant']):r for r in archived}
    cases, suites = [], []
    for size, capacity in plan['configurations']:
        operations, graph = fixture(size)
        faults = [m for m in plan['evaluation_faults']
                  if eligible({'mutant':m,'capacity':capacity},plan)]
        for seed in range(plan['seeds']):
            ordering = list(METHODS)
            random.Random(38171 + seed).shuffle(ordering)
            orders_by_method = {}
            for method in ordering:
                start = time.perf_counter()
                if method == 'dfs_restart':
                    orders, attempts = restarted(graph, seed, budget, sleep_orders)
                else:
                    orders, _ = build_suite(method, size, capacity, seed, budget, model)
                    attempts = ''
                elapsed = (time.perf_counter() - start) * 1e3
                orders_by_method[method] = orders
                for order in orders:
                    done = set()
                    for hook in order:
                        assert hook not in done and graph[hook] <= done
                        done.add(hook)
                    assert done == graph.keys()
                    assert replay(order,size,capacity,None,model,operations)==(None,None)
                applications = {tuple(h for h in order if h[2]=='apply') for order in orders}
                suites.append(dict(requests=size,capacity=capacity,seed=seed,method=method,
                                   schedules=len(orders),distinct=len(set(map(tuple,orders))),
                                   distinct_application_orders=len(applications),
                                   prefix=common_prefix(orders),attempts=attempts,
                                   generation_ms=elapsed))
                for mutant in faults:
                    first_c = first_a = None
                    for index, order in enumerate(orders,1):
                        c,a = replay(order,size,capacity,mutant,model,operations)
                        if c is not None and first_c is None: first_c=index
                        if a is not None and first_a is None: first_a=index
                    first_b = min((i for i in (first_c,first_a) if i is not None),default=None)
                    row=dict(requests=size,capacity=capacity,seed=seed,method=method,mutant=mutant,
                             conformance=first_c,audit=first_a,combined=first_b)
                    if method != 'dfs_restart':
                        ref=archive[size,capacity,seed,method,mutant]
                        assert all(row[k]==ref[k] for k in MODES),(row,ref)
                    cases.append(row)
            assert tuple(orders_by_method['canonical_independence'][0]) == orders_by_method['dfs_restart'][0]
        print('Completed',size,capacity,flush=True)

    counts=[]
    for method in METHODS:
        for size,capacity in [*plan['configurations'],(0,0)]:
            selected=[r for r in cases if r['method']==method and
                      (not size or (size,capacity)==(r['requests'],r['capacity']))]
            for b in plan['budgets']:
                counts.append(dict(requests=size,capacity=capacity,method=method,budget=b,
                                   qualified=len(selected),**{k:sum(r[k] is not None and r[k]<=b
                                                                    for r in selected) for k in MODES}))
    save_csv(args.output/'suites.csv',suites)
    save_csv(args.output/'trial_first_detection.csv',cases)
    save_csv(args.output/'counts.csv',counts)
    summary={'commit':subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip(),
             'model_sha256':hashlib.sha256(model_path.read_bytes()).hexdigest(),
             'python':platform.python_version(),'sqlite':sqlite3.sqlite_version,'platform':platform.platform(),
             'suites':len(suites),'qualified_trial_rows':len(cases),
             'reference_replays':sum(r['schedules'] for r in suites),
             'mutant_replays':sum(r['schedules']*sum(eligible({'mutant':m,'capacity':r['capacity']},plan)
                                      for m in plan['evaluation_faults']) for r in suites),
             'coverage':[]}
    for size,capacity in plan['configurations']:
        for m in METHODS:
            g=[r for r in suites if (r['requests'],r['capacity'],r['method'])==(size,capacity,m)]
            summary['coverage'].append(dict(requests=size,capacity=capacity,method=m,
                prefix_median=statistics.median(r['prefix'] for r in g),
                prefix_min=min(r['prefix'] for r in g),prefix_max=max(r['prefix'] for r in g),
                distinct_app_median=statistics.median(r['distinct_application_orders'] for r in g),
                schedule_min=min(r['schedules'] for r in g),
                attempts_max=max((int(r['attempts']) for r in g if r['attempts']!=''),default=None),
                generation_ms_median=statistics.median(r['generation_ms'] for r in g)))
    (args.output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')


if __name__=='__main__':
    main()
