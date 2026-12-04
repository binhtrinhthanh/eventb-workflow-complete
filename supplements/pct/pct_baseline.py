"""PCT, d=2, with one two-step logical thread per operation occurrence."""
import argparse
import csv
import itertools
import json
import platform
import random
import sqlite3
import subprocess
import sys
from pathlib import Path

MODES = ('conformance','audit','combined')


def pct_order(graph, ranking, change):
    """Choose highest-priority runnable thread and demote at one dynamic step."""
    priority = {tid: rank for rank, tid in enumerate(ranking, 2)}
    done = set()
    order = []
    for step in range(1, len(graph) + 1):
        ready = [hook for hook, pred in graph.items() if hook not in done and pred <= done]
        assert ready and len({hook[:2] for hook in ready}) == len(ready)
        hook = max(ready, key=lambda hook: priority[hook[:2]])
        order.append(hook)
        done.add(hook)
        if step == change:
            priority[hook[:2]] = 1
    assert done == graph.keys()
    return order


def isolated_control(fixture, model, replay):
    operations, graph = fixture(2)
    ops = {tid: op for tid, op in operations.items() if tid[1] == 'reserve'}
    graph = {hook: pred for hook, pred in graph.items() if hook[:2] in ops}
    orders = [order for order in itertools.permutations(graph)
              if all(pred <= set(order[:i]) for i,hook in enumerate(order) for pred in [graph[hook]])]
    failures = set()
    for order in orders:
        assert replay(order,2,1,None,model,ops) == (None,None)
        if replay(order,2,1,'reserve_cached',model,ops)[0] is not None:
            failures.add(order)
    edges = [(a,b) for a in graph for b in graph if a[:2] != b[:2]]
    def sufficient(cs):
        compatible = [o for o in orders if all(o.index(a)<o.index(b) for a,b in cs)]
        return bool(compatible) and all(o in failures for o in compatible)
    assert not any(sufficient([edge]) for edge in edges)
    ids = list(ops)
    assert sufficient([(ids[0]+('probe',),ids[1]+('apply',)),
                       (ids[1]+('probe',),ids[0]+('apply',))])
    choices = [{'ranking': ranking,'change_step': point,'order':order,
                'detects':tuple(order) in failures}
               for ranking in itertools.permutations(ops) for point in range(1,len(graph)+1)
               for order in [pct_order(graph,ranking,point)]]
    return dict(mutant='reserve_cached',n=len(ops),k=len(graph),depth=2,
                legal_schedules=len(orders),failing_schedules=len(failures),
                pct_outcomes=len(choices),pct_detecting_outcomes=sum(c['detects'] for c in choices),
                choices=choices)


def write_csv(path, rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('repo',type=Path)
    p.add_argument('output',type=Path)
    a=p.parse_args()
    repo=a.repo.resolve()
    sys.path[:0]=[str(repo/'code'),str(repo/'scripts/supplemental')]
    from ablation_review import replay
    from analyse import eligible
    from eventb import Model
    from scheduling import fixture
    a.output.mkdir(parents=True,exist_ok=False)
    plan=json.loads((repo/'plan.json').read_text())
    model=Model(repo/'model/SharedWorkflow/Resource.bum')
    control=isolated_control(fixture,model,replay)
    (a.output/'depth2_control.json').write_text(json.dumps(control,indent=2)+'\n')
    rows=[]; suites=[]
    budget=max(plan['budgets'])
    for n,c in plan['configurations']:
        operations,graph=fixture(n)
        faults=[m for m in plan['evaluation_faults'] if eligible(dict(mutant=m,capacity=c),plan)]
        for seed in range(plan['seeds']):
            rng=random.Random(seed)
            first={m:[None,None] for m in faults}
            suite=[]
            change_points=[]
            rankings=[]
            for j in range(1,budget+1):
                ranking=list(operations)
                rng.shuffle(ranking)
                point=rng.randint(1,len(graph))
                order=pct_order(graph,ranking,point)
                assert replay(order,n,c,None,model,operations)==(None,None)
                suite.append(order)
                change_points.append(point);rankings.append(ranking)
                for mutant in faults:
                    for i,hit in enumerate(replay(order,n,c,mutant,model,operations)):
                        if first[mutant][i] is None and hit is not None:
                            first[mutant][i]=j
            suites.append(dict(requests=n,capacity=c,seed=seed,n_threads=len(operations),
                               k_steps=len(graph),change_points=change_points,rankings=rankings,
                               distinct_schedules=len(set(map(tuple,suite))),orders=suite))
            for m,(conf,audit) in first.items():
                both=min((v for v in (conf,audit) if v is not None),default=None)
                rows.append(dict(requests=n,capacity=c,seed=seed,mutant=m,conformance=conf,audit=audit,combined=both))
        print('Completed',n,c,flush=True)
    counts=[]
    for n,c in [*plan['configurations'],(0,0)]:
        for b in plan['budgets']:
            selected=[r for r in rows if not n or (n,c)==(r['requests'],r['capacity'])]
            counts.append(dict(requests=n,capacity=c,budget=b,qualified=len(selected),
                               **{k:sum(r[k] is not None and r[k]<=b for r in selected) for k in MODES}))
    write_csv(a.output/'pct_trials.csv',rows)
    write_csv(a.output/'pct_counts.csv',counts)
    with (a.output/'pct_schedules.jsonl').open('w') as out:
        for s in suites: out.write(json.dumps(s,separators=(',',':'))+'\n')
    metadata=dict(commit=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip(),
                  python=platform.python_version(),sqlite=sqlite3.sqlite_version,
                  suites=len(suites),reference_replays=len(suites)*budget,
                  mutant_replays=len(rows)*budget,qualified_trials=len(rows))
    (a.output/'environment.json').write_text(json.dumps(metadata,indent=2)+'\n')


if __name__=='__main__':
    main()
