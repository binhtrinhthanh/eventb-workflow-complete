"""Cross-check PCT hook replays with one actual Python worker per operation."""
import argparse
import itertools
import json
import queue
import sqlite3
import sys
import threading
from pathlib import Path
from unittest.mock import patch

from pct_baseline import pct_order


def controlled_replay(order, n, c, mutant, model, operations, Service):
    # One in-memory database per replay. The controller waits after each hook,
    # so connection access is serialized across the workers and controller.
    connect = sqlite3.connect
    with patch('runtime.sqlite3.connect',
               side_effect=lambda *a, **kw: connect(*a, check_same_thread=False, **kw)):
        service = Service(n,c,mutant)
    pending={tid:queue.Queue() for tid in operations}
    done=queue.Queue()
    observed_threads=set()

    def worker(tid):
        for phase in iter(pending[tid].get,None):
            try:
                op=operations[tid]
                result=service.probe(op) if phase=='probe' else service.apply(op)
                done.put((threading.get_ident(),result,None))
            except Exception as exc:
                done.put((threading.get_ident(),None,exc))

    threads=[threading.Thread(target=worker,args=(tid,),daemon=True) for tid in pending]
    for t in threads: t.start()
    first_c=first_a=None
    state=model.initialise(n,c)
    try:
        if service.snapshot()!=state or model.errors(state): first_c=0
        for number,hook in enumerate(order,1):
            tid,phase=hook[:2],hook[2]
            op=operations[tid]
            before=service.snapshot()
            pending[tid].put(phase)
            tid_os, result, error=done.get(timeout=10)
            if error: raise error
            observed_threads.add(tid_os)
            actual=service.snapshot()
            if phase=='probe':
                if first_c is None and actual!=before: first_c=number
                continue
            event=model.events[op.action]
            enabled=event.enabled(state,op.parameters)
            if enabled: state=event.apply(state,op.parameters)
            accepted,observations=result
            if first_c is None and (enabled!=accepted or actual!=state
                                   or model.errors(actual) or (not accepted and observations)):
                first_c=number
            if first_a is None and service.audit(observations): first_a=number
        assert len(observed_threads)==len(operations)
    finally:
        for q in pending.values(): q.put(None)
        for t in threads: t.join(timeout=10)
        service.close()
        assert not any(t.is_alive() for t in threads)
    return first_c,first_a


def main():
    p=argparse.ArgumentParser()
    p.add_argument('repo',type=Path)
    p.add_argument('results',type=Path)
    a=p.parse_args()
    repo=a.repo.resolve()
    sys.path[:0]=[str(repo/'code'),str(repo/'scripts/supplemental')]
    from ablation_review import replay
    from analyse import eligible
    from eventb import Model
    from runtime import Service
    from scheduling import fixture
    model=Model(repo/'model/SharedWorkflow/Resource.bum')
    plan=json.loads((repo/'plan.json').read_text())
    control=json.loads((a.results/'depth2_control.json').read_text())
    ops,graph=fixture(2)
    ops={tid:op for tid,op in ops.items() if tid[1]=='reserve'}
    graph={h:p for h,p in graph.items() if h[:2] in ops}
    control_checks=[]
    for ranks in itertools.permutations(ops):
        for point in range(1,5):
            order=pct_order(graph,ranks,point)
            result=controlled_replay(order,2,1,'reserve_cached',model,ops,Service)
            assert result==replay(order,2,1,'reserve_cached',model,ops)
            control_checks.append(dict(ranking=ranks,change_point=point,first_hook_failures=result))
    assert sum(r['first_hook_failures'][0] is not None for r in control_checks)==control['pct_detecting_outcomes']
    workflow=[]
    with (a.results/'pct_schedules.jsonl').open() as f:
        for line in f:
            row=json.loads(line)
            if row['seed']!=0: continue
            n,c=row['requests'],row['capacity']
            ops,_=fixture(n)
            for j,raw in enumerate(row['orders'],1):
                order=list(map(tuple,raw))
                faults=[None,*[m for m in plan['evaluation_faults'] if eligible(dict(mutant=m,capacity=c),plan)]]
                for fault in faults:
                    result=controlled_replay(order,n,c,fault,model,ops,Service)
                    assert result==replay(order,n,c,fault,model,ops),(n,c,j,fault,result)
                    workflow.append(dict(requests=n,capacity=c,seed=0,replay=j,n_workers=len(ops),mutant=fault,first_hook_failures=result))
    (a.results/'threaded_crosscheck.json').write_text(json.dumps(dict(control=control_checks,workflow=workflow),indent=2)+'\n')
    print('Matched worker-thread and sequential traces at first-failure indices:',len(workflow),'workflow replays and',len(control_checks),'controls')


if __name__=='__main__':
    main()
