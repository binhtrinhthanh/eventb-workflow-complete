"""Reproduce the supplementary diagnostics against the manuscript repository."""
import argparse
import collections
import csv
import itertools
import json
from pathlib import Path
import random
import statistics
import sys
import time

parser = argparse.ArgumentParser()
parser.add_argument("repository", type=Path)
parser.add_argument("--output", type=Path, required=True)
parser.add_argument("--ablation", type=Path)
parser.add_argument("--timing", type=Path)
parser.add_argument("--phase", choices=["functional", "timing", "baseline", "all"], default="all")
args = parser.parse_args()
root = args.repository.resolve()
out = args.output.resolve()
out.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(root / "code"), str(root / "scripts/supplemental")]
from analyse import eligible
from eventb import Model
from experiment import replay
from runtime import MUTANTS, Service
from scheduling import Operation, build_suite, extract_objectives, fixture, random_order, synthesize
from ablation_review import replay as paired_replay

model = Model(root / "model/SharedWorkflow/Resource.bum")
plan = json.loads((root / "plan.json").read_text())

def save(name, data):
    if not data:
        raise ValueError(name)
    with (out / name).open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=data[0].keys())
        writer.writeheader()
        writer.writerows(data)

def legal(order, graph):
    done = set()
    for hook in order:
        if hook not in graph or hook in done or graph[hook] - done:
            return False
        done.add(hook)
    return done == graph.keys()

def check_replay(order, operations, graph, size, capacity, service_type=Service, mutant=None, transitions=None):
    assert legal(order, graph)
    state = model.initialise(size, capacity)
    trace = []
    service = service_type(size, capacity, mutant)
    try:
        assert service.snapshot() == state
        for i, hook in enumerate(order, 1):
            op = operations[hook[:2]]
            event = model.events[op.action]
            if hook[-1] == "probe":
                before = service.snapshot()
                service.probe(op)
                assert service.snapshot() == before == state
                continue
            before = state
            expected = event.enabled(state, op.parameters)
            if expected:
                state = event.apply(state, op.parameters)
            accepted, observations = service.apply(op)
            if transitions is not None:
                transitions[i] = (before, state)
            trace.append(dict(index=i, operation=op.name, request=op.request,
                              epoch=op.epoch, expected=expected, accepted=accepted,
                              state_match=service.snapshot() == state, effects=observations,
                              audit=service.audit(observations)))
            if accepted != expected or service.snapshot() != state:
                break
    finally:
        service.close()
    return trace

class DuplicateEffectService(Service):
    """Single illustrative fault after an otherwise valid Execute."""
    def apply(self, operation):
        accepted, observations = super().apply(operation)
        if accepted and operation.action == "Execute":
            with self.db:
                self.db.execute("INSERT INTO effects VALUES (?)", (operation.request,))
            observations = observations + [observations[-1]]
        return accepted, observations

def directed_diagnostics():
    ops, graph = fixture(1)
    for name, action in (("execute_epoch1", "Execute"), ("ack_epoch1", "Acknowledge")):
        op = Operation(0, name, action, 1)
        ops[op.identity] = op
        dependency = "handoff" if action == "Execute" else "execute_epoch1"
        graph[op.identity + ("probe",)] = {(0, dependency, "apply")}
        graph[op.identity + ("apply",)] = {op.identity + ("probe",)}
    order = [(0, name, step) for name,step in [
        ("reserve","probe"), ("reserve","apply"), ("execute","probe"),
        ("handoff","probe"), ("handoff","apply"), ("execute","apply"),
        ("execute_epoch1","probe"), ("execute_epoch1","apply"),
        ("ack","probe"), ("ack","apply"),
        ("ack_epoch1","probe"), ("ack_epoch1","apply")]]
    pending = set(order)
    while len(order) < len(graph):
        hook = next(h for h,pred in graph.items() if h not in pending and pred <= pending)
        order.append(hook)
        pending.add(hook)
    traces = {}
    for mutant in [None,"execute_cached","execute_old_epoch","ack_old_epoch"]:
        t = check_replay(order,ops,graph,1,1,mutant=mutant)
        traces[mutant or "reference"] = t
        if mutant:
            assert t[-1]["expected"] is False and t[-1]["accepted"] is True and t[-1]["audit"]
        else:
            assert all(x["state_match"] and x["expected"]==x["accepted"] and not x["audit"] for x in t)
            outcomes = {x["operation"]:x["accepted"] for x in t}
            assert outcomes["execute"] is False and outcomes["execute_epoch1"] is True
            assert outcomes["ack"] is False and outcomes["ack_epoch1"] is True
    duplicate = check_replay(order,ops,graph,1,1,DuplicateEffectService)
    assert all(x["state_match"] and x["accepted"]==x["expected"] for x in duplicate)
    assert next(x for x in duplicate if x["audit"])["audit"]==["duplicate_effect"]
    traces["duplicate_effect"] = duplicate
    # Negative mutations of an otherwise legal schedule, independent of
    # the generator: invert the endpoints of each declared precedence.
    rejected=0
    for successor, predecessors in graph.items():
        for pred in predecessors:
            bad=order[:]
            i,j=bad.index(pred),bad.index(successor)
            bad[i],bad[j]=bad[j],bad[i]
            assert not legal(bad,graph)
            rejected+=1
    (out/"directed_witnesses.json").write_text(json.dumps(
        dict(order=order, rejected_edge_reversals=rejected, traces=traces), indent=2))

def coverage():
    rows=[]
    for size,capacity in plan["configurations"]:
        ops,graph=fixture(size)
        pairs=[(g["a"],g["b"]) for g in extract_objectives(model,ops,graph)]
        for method in plan["methods"]:
            seen=set()
            observed=set()
            invalidated=set()
            per_suite=[]
            for seed in range(plan["seeds"]):
                suite,_=build_suite(method,size,capacity,seed,16,model)
                assert len(suite)==16
                suite_invalidated=set()
                for order in suite:
                    assert legal(order,graph)
                    transitions={}
                    trace=check_replay(order,ops,graph,size,capacity,transitions=transitions)
                    assert len(trace)==len(ops)
                    assert all(x["state_match"] and x["expected"]==x["accepted"] and not x["audit"] for x in trace)
                    pos={h:i for i,h in enumerate(order,1)}
                    accepted={t["index"] for t in trace if t["accepted"]}
                    for a,b in pairs:
                        pa,pb=pos[a+("probe",)],pos[b+("probe",)]
                        aa,ab=pos[a+("apply",)],pos[b+("apply",)]
                        first=min(aa,ab)
                        if max(pa,pb)<first:
                            seen.add((a,b))
                            if first in accepted:
                                observed.add((a,b))
                                later=ops[b if first==aa else a]
                                guard=model.events[later.action].enabled
                                before,after=transitions[first]
                                if guard(before,later.parameters) and not guard(after,later.parameters):
                                    suite_invalidated.add((a,b))
                invalidated.update(suite_invalidated)
                per_suite.append(len(suite_invalidated))
            rows.append(dict(requests=size,capacity=capacity,method=method,
                             candidates=len(pairs),overlap_pattern=len(seen),
                             first_application_accepted=len(observed),
                             guard_invalidated=len(invalidated),
                             median_guard_invalidated_per_suite=statistics.median(per_suite)))
    save("observed_interference.csv",rows)

def statistics_outputs():
    source=args.ablation or root/"results/supplemental/ablation.json"
    rows=json.loads(source.read_text())
    groups=collections.defaultdict(list)
    for row in rows:
        if eligible(row,plan):
            groups[row["requests"],row["capacity"],row["method"],row["mutant"]].append(row)
    grid=[]
    for (n,c,method,mutant),trials in sorted(groups.items()):
        for budget in range(1,17):
            grid.append(dict(requests=n,capacity=c,method=method,mutant=mutant,budget=budget,
                             trials=len(trials),**{mode:sum(r[mode] is not None and r[mode]<=budget for r in trials)
                                                  for mode in ("conformance","audit","combined")}))
    save("per_mutant_all_budgets.csv",grid)
    rng=random.Random(20261202)
    seeds=range(plan["seeds"])
    samples=[[rng.randrange(len(seeds)) for _ in seeds] for _ in range(10000)]
    curve=[]
    differences=[]
    for method in plan["methods"]:
        x=[r for trials in groups.values() for r in trials if r["method"]==method]
        assert len(x)==550
        for b in range(1,17):
            counts=[sum(r["seed"]==seed and r["audit"] is not None and r["audit"]<=b for r in x) for seed in seeds]
            draws=sorted(sum(counts[i] for i in sample) for sample in samples)
            curve.append(dict(method=method,budget=b,detected=sum(counts),trials=550,
                              low=draws[249],high=draws[9749]))
    for b in plan["budgets"]:
        by_method={}
        for method in ("model_conflicts","random"):
            by_method[method]={(r["requests"],r["capacity"],r["seed"],r["mutant"]):r
                for trials in groups.values() for r in trials if r["method"]==method}
        for mode in ("conformance","audit","combined"):
            wins=losses=0
            for key,row in by_method["model_conflicts"].items():
                a=row[mode]
                z=by_method["random"][key][mode]
                win=(a is not None and a<=b)-(z is not None and z<=b)
                wins+=win>0
                losses+=win<0
            differences.append(dict(budget=b,mode=mode,model_only=wins,random_only=losses))
    save("paired_discordance.csv",differences)
    save("bootstrap_curves.csv",curve)

def priority_baseline():
    """One priority change (depth-2 PCT-inspired) on the adapter DAG."""
    rows=[]
    for n,c in plan["configurations"]:
        ops,graph=fixture(n)
        for seed in range(plan["seeds"]):
            rng=random.Random(seed)
            mutants=[m for m in plan["evaluation_faults"]
                     if eligible({"mutant":m,"capacity":c},plan)]
            first={m:[None,None] for m in mutants}
            start=time.perf_counter()
            suite=[]
            for _ in range(16):
                requests=list(range(n))
                rng.shuffle(requests)
                rank={r:i for i,r in enumerate(requests)}
                change=rng.randrange(1,len(graph)+1)
                order=[]
                done=set()
                for step in range(1,len(graph)+1):
                    enabled=[h for h,p in graph.items() if h not in done and p <= done]
                    priority=min(rank[h[0]] for h in enabled)
                    hook=rng.choice([h for h in enabled if rank[h[0]]==priority])
                    if step==change:
                        rank[hook[0]]=n
                    order.append(hook)
                    done.add(hook)
                assert legal(order,graph)
                suite.append(order)
            generation=1000*(time.perf_counter()-start)
            for j,order in enumerate(suite,1):
                assert paired_replay(order,n,c,None,model,ops)==(None,None)
                for m in mutants:
                    result=paired_replay(order,n,c,m,model,ops)
                    for index,found in enumerate(result):
                        if first[m][index] is None and found is not None:
                            first[m][index]=j
            for m,(conf,audit) in first.items():
                combined=min((v for v in (conf,audit) if v is not None),default=None)
                rows.append(dict(requests=n,capacity=c,seed=seed,mutant=m,
                                conformance=conf,audit=audit,combined=combined,
                                generation_ms=generation))
    save("priority_baseline.csv",rows)

def lazy_schedules(method,size,capacity,seed,budget):
    rng=random.Random(seed)
    ops,graph=fixture(size)
    if method=="model_conflicts":
        goals=extract_objectives(model,ops,graph)
        rng.shuffle(goals)
        for goal in goals:
            order=synthesize(goal,ops,graph,model,size,capacity,rng)
            if order is not None:
                yield order
                budget-=1
                if budget==0:
                    return
    for _ in range(budget):
        yield random_order(graph,rng)

def timing():
    rows=[]
    for n,c in plan["configurations"]:
        for seed in range(plan["seeds"]):
            methods=["random","model_conflicts"]
            random.Random(20261202+seed).shuffle(methods)
            for method in methods:
                suite,_=build_suite(method,n,c,seed,16,model)
                assert suite==list(lazy_schedules(method,n,c,seed,16))
                for mutant in plan["evaluation_faults"]:
                    if not eligible({"mutant":mutant,"capacity":c},plan):
                        continue
                    strategies=["batch","on_demand"]
                    random.Random(seed+sum(map(ord,mutant))).shuffle(strategies)
                    found={}
                    for strategy in strategies:
                        start=time.perf_counter()
                        orders=(build_suite(method,n,c,seed,16,model)[0] if strategy=="batch"
                                else lazy_schedules(method,n,c,seed,16))
                        first=None
                        for j,order in enumerate(orders,1):
                            if replay(order,n,c,mutant,model)[0]:
                                first=j
                                break
                        elapsed=1000*(time.perf_counter()-start)
                        found[strategy]=first
                        rows.append(dict(requests=n,capacity=c,method=method,seed=seed,
                            mutant=mutant,strategy=strategy,index=first,elapsed_ms=elapsed))
                    assert found["batch"]==found["on_demand"]
    save("on_demand_timing.csv",rows)
    scale=[]
    for n,c in itertools.product((16,32,64),(2,8)):
        for seed in range(3):
            for method in ("random","model_conflicts"):
                start=time.perf_counter()
                suite,stats=build_suite(method,n,c,seed,16,model)
                elapsed=1000*(time.perf_counter()-start)
                assert len(suite)==16
                scale.append(dict(requests=n,capacity=c,method=method,seed=seed,
                                  generation_ms=elapsed,**stats))
    save("scale_generation.csv",scale)
    source=args.timing or root/"results/standalone_timing.csv"
    by_config=collections.defaultdict(list)
    for row in csv.DictReader(source.open()):
        by_config[int(row["requests"]),int(row["capacity"]),row["method"]].append(float(row["end_to_end_suite_ms"]))
    summary=[]
    for (n,c,method),values in sorted(by_config.items()):
        q1,_,q3=statistics.quantiles(values,n=4,method="inclusive")
        summary.append(dict(requests=n,capacity=c,method=method,repetitions=len(values),
                            median_ms=statistics.median(values),q1_ms=q1,q3_ms=q3))
    save("suite_timing_iqr.csv",summary)

if args.phase in ("functional","all"):
    directed_diagnostics()
    statistics_outputs()
    coverage()
if args.phase in ("timing","all"):
    timing()

if args.phase in ("baseline","all"):
    priority_baseline()
