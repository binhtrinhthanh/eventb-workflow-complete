"""Check generated hook clauses with Z3 and replay the exact XML on finite instances."""
import argparse
from collections import Counter, deque
import itertools
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import z3 as z

PARSER = argparse.ArgumentParser()
PARSER.add_argument("repository", type=Path)
PARSER.add_argument("project", type=Path)
PARSER.add_argument("--output", type=Path, required=True)
A = PARSER.parse_args()
sys.path.insert(0, str((A.repository / "code").resolve()))
from eventb import Model, NS, parse
from runtime import Service
from scheduling import Operation

BASE = Model(A.repository / "model/SharedWorkflow/Resource.bum")
BASE_XML = ET.parse(A.project / "Resource.bum").getroot()
HOOK_XML = ET.parse(A.project / "ResourceHooks.bum").getroot()
NEW = ("pending", "finished", "validAtProbe")
HOOKS = ("ValidateExecuteOK", "ValidateExecuteFail", "ApplyExecuteOK", "ApplyExecuteReject")
ELEMENTS = {e.get(NS+"label"):e for e in HOOK_XML.findall(NS+"event")}

def guard_expr(text):
    negative = text.startswith("¬")
    expr = text[1:] if negative else text
    expr = expr.replace("reqOf(o)", "boundReq").replace("epochOf(o)", "boundEpoch")
    return negative, parse(expr)

GUARDS = {name:[guard_expr(n.get(NS+"predicate")) for n in ELEMENTS[name].findall(NS+"guard")]
          for name in HOOKS}
UPDATES = {}
for name in HOOKS:
    UPDATES[name] = {}
    for node in ELEMENTS[name].findall(NS+"action"):
        key, expr = node.get(NS+"assignment").split("≔")
        UPDATES[name][key.strip()] = parse(expr.strip())

def structural_check():
    assert (A.project/"Resource.bum").read_bytes() == (A.repository/"proof/SharedWorkflow/Resource.bum").read_bytes()
    assert (A.project/"Pool.buc").read_bytes() == (A.repository/"proof/SharedWorkflow/Pool.buc").read_bytes()
    for event in BASE_XML.findall(NS+"event"):
        name=event.get(NS+"label")
        if name in ("INITIALISATION","Execute"):
            continue
        concrete = ELEMENTS[name]
        ref, *clauses = list(concrete)
        assert ref.tag == NS+"refinesEvent" and ref.get(NS+"target")==name
        assert [(e.tag,e.attrib) for e in clauses]==[(e.tag,e.attrib) for e in event]
    assert ELEMENTS["ApplyExecuteOK"].find(NS+"refinesEvent").get(NS+"target")=="Execute"
    for name in HOOKS:
        assert ELEMENTS[name].get(NS+"convergence")==("0" if name=="ApplyExecuteOK" else "1")
    assert HOOK_XML.find(NS+"variant").get(NS+"expression") == \
        "((OCC ∖ (pending ∪ finished)) × {0}) ∪ ((OCC ∖ finished) × {1})"
    assert {n.get(NS+"predicate") for n in HOOK_XML.findall(NS+"invariant")} == {
        "pending ⊆ OCC","finished ⊆ OCC","pending ∩ finished = ∅","validAtProbe ⊆ pending"}
    initial = ELEMENTS["INITIALISATION"]
    assignments = [node.get(NS+"assignment") for node in initial.findall(NS+"action")]
    base_init=next(e for e in BASE_XML.findall(NS+"event") if e.get(NS+"label")=="INITIALISATION")
    assert assignments == [node.get(NS+"assignment") for node in base_init.findall(NS+"action")] + [
        name+" ≔ ∅" for name in NEW]

def symbolic(expression, env):
    op, args = expression.op, expression.args
    if op == "name":
        return env[args[0]]
    if op == "integer":
        return z.IntVal(args[0])
    if op == "set":
        result=z.EmptySet(z.IntSort())
        for term in args:
            result=z.SetAdd(result,symbolic(term,env))
        return result
    a,b=(symbolic(term,env) for term in args)
    semantics={"=":lambda:a==b, "∧":lambda:z.And(a,b), "⇒":lambda:z.Implies(a,b),
               "∈":lambda:z.IsMember(a,b), "∉":lambda:z.Not(z.IsMember(a,b)),
               "∪":lambda:z.SetUnion(a,b), "∖":lambda:z.SetDifference(a,b)}
    return semantics[op]()

def symbolic_checks():
    names=("REQ","OCC","held","moved","effected","pending","finished","validAtProbe")
    env={n:z.Const(n,z.SetSort(z.IntSort())) for n in names}
    env.update({n:z.Int(n) for n in ("o","r","v","boundReq","boundEpoch")})
    o,r,v = (env[n] for n in ("o","r","v"))
    occ=env["OCC"]
    empty=z.EmptySet(z.IntSort())
    def invariant(x):
        return z.And(z.IsSubset(x["pending"],occ), z.IsSubset(x["finished"],occ),
                     z.SetIntersect(x["pending"],x["finished"])==empty,
                     z.IsSubset(x["validAtProbe"],x["pending"]))
    domain=z.And(z.IsMember(env["boundReq"],env["REQ"]),
                 z.Or(env["boundEpoch"]==0,env["boundEpoch"]==1))
    binding=z.And(z.IsMember(o,occ),r==env["boundReq"],v==env["boundEpoch"])
    guard={name:z.And(*[z.Not(symbolic(p,env)) if neg else symbolic(p,env)
                         for neg,p in GUARDS[name]]) for name in HOOKS}
    enabled=z.And(*[symbolic(p,env) for p in BASE.events["Execute"].guards.values()])
    results={}
    def prove(name,hypothesis,goal):
        solver=z.Solver()
        solver.set(timeout=5000)
        solver.add(hypothesis,z.Not(goal))
        answer=solver.check()
        if answer != z.unsat:
            raise AssertionError((name,str(answer),str(solver.model()) if answer==z.sat else ""))
        results[name]="unsat"
    premise=z.And(invariant(env),domain)
    prove("initial_lifecycle_invariants",True,invariant(dict(env,**{n:empty for n in NEW})))
    for name in HOOKS:
        post=dict(env,**{n:symbolic(p,env) for n,p in UPDATES[name].items()})
        hyp=z.And(premise,guard[name])
        prove(name+"/lifecycle_invariants",hyp,invariant(post))
        if name=="ApplyExecuteOK":
            prove(name+"/guard_strengthening",hyp,enabled)
            expected=symbolic(BASE.events["Execute"].assignments["effected"],env)
        else:
            expected=env["effected"]
        assert not set(UPDATES[name]) - set(NEW) - {"effected"}
        prove(name+"/abstract_projection",hyp,post["effected"]==expected)
        # The cardinality argument uses the established singleton migrations.
        fresh=z.SetDifference(occ,z.SetUnion(env["pending"],env["finished"]))
        after=z.SetDifference(occ,z.SetUnion(post["pending"],post["finished"]))
        if name.startswith("Validate"):
            prove(name+"/fresh_to_pending",hyp,z.And(
                z.IsMember(o,fresh),after==z.SetDel(fresh,o),
                post["pending"]==z.SetAdd(env["pending"],o)))
        else:
            prove(name+"/pending_to_finished",hyp,z.And(
                z.IsMember(o,env["pending"]),after==fresh,
                post["pending"]==z.SetDel(env["pending"],o),
                post["finished"]==z.SetAdd(env["finished"],o)))
    ready=z.And(premise,binding,z.IsMember(o,env["pending"]))
    prove("exclusive_and_complete_apply",ready,z.Xor(guard["ApplyExecuteOK"],guard["ApplyExecuteReject"]))
    fresh=z.And(premise,binding,z.Not(z.IsMember(o,z.SetUnion(env["pending"],env["finished"]))))
    prove("exclusive_and_complete_validation",fresh,z.Xor(guard["ValidateExecuteOK"],guard["ValidateExecuteFail"]))
    stale=z.And(ready,v==0,z.IsMember(r,env["moved"]),z.IsMember(o,env["validAtProbe"]))
    s=z.Solver(); s.add(stale); assert s.check()==z.sat
    prove("cached_epoch_zero_cannot_commit_after_transfer",stale,guard["ApplyExecuteReject"])
    return results

def executable_step(name,state,call):
    o,r,v=call
    env=state|{"o":o,"r":r,"v":v,"boundReq":r,"boundEpoch":v}
    if not all(bool(p.eval(env)) != neg for neg,p in GUARDS[name]):
        return None
    return state|{key:p.eval(env) for key,p in UPDATES[name].items()}

def projection(state):
    return {key:value for key,value in state.items() if key not in NEW}

def abstract_step(name,state,params):
    event=BASE.events[name]
    return event.apply(state,params) if event.enabled(state,params) else None

def checked_step(name,state,call):
    after=executable_step(name,state,call)
    if after is None:
        return None
    pre=projection(state)
    _,r,v=call
    expected=abstract_step("Execute",pre,{"r":r,"v":v}) if name=="ApplyExecuteOK" else pre
    assert expected is not None and projection(after)==expected
    occ=pre["OCC"]
    def variant(s):
        return 2*len(occ-(s["pending"]|s["finished"]))+len(s["pending"])
    assert after["pending"]<=occ and after["finished"]<=occ
    assert not after["pending"]&after["finished"] and after["validAtProbe"]<=after["pending"]
    assert not BASE.errors(projection(after)) and variant(after)==variant(state)-1
    return after

def initial(n,capacity,calls):
    return BASE.initialise(n,capacity)|{"OCC":frozenset(o for o,_,_ in calls)}|{
        n:frozenset() for n in NEW}

def explore(n,capacity,repeats):
    calls=[(i,r,v) for i,(r,v,_) in enumerate(itertools.product(range(n),range(2),range(repeats)))]
    init=initial(n,capacity,calls)
    todo=deque([init])
    def key(s): return tuple(s.values())
    seen={key(init)}
    counts=Counter()
    external=[e for e in BASE.events if e not in ("INITIALISATION","Execute")]
    while todo:
        state=todo.popleft()
        def add(kind,after):
            if after is None:
                return
            counts[kind]+=1
            if key(after) not in seen:
                seen.add(key(after))
                todo.append(after)
        for call in calls:
            o=call[0]
            successors={name:checked_step(name,state,call) for name in HOOKS}
            assert sum(s is not None for s in successors.values())==(0 if o in state["finished"] else 1)
            for name,after in successors.items(): add(name,after)
        for name in external:
            for r in range(n):
                for v in (range(2) if name=="Acknowledge" else (0,)):
                    result=abstract_step(name,projection(state),{"r":r,"v":v})
                    if result is not None:
                        assert not BASE.errors(result)
                        add(name,state|result)
    return {"requests":n,"capacity":capacity,"occurrences":len(calls),"reachable_states":len(seen),
            "enabled_transitions":sum(counts.values()),"events":dict(counts)}

def replay():
    old,new=(0,0,0),(1,0,1)
    state=initial(1,1,[old,new])
    service=Service(1,1)
    trace=[]
    res, transfer=Operation(0,"reserve","Reserve"),Operation(0,"handoff","Transfer")
    old_op,new_op=Operation(0,"epoch0","Execute",0),Operation(0,"epoch1","Execute",1)
    expected=[("Reserve",res,None,True),("ValidateExecuteOK",old_op,old,None),
              ("Transfer",transfer,None,True),("ApplyExecuteReject",old_op,old,False),
              ("ValidateExecuteOK",new_op,new,None),("ApplyExecuteOK",new_op,new,True)]
    try:
        for event,op,call,accept in expected:
            if call is None:
                service.probe(op)
                state=state|abstract_step(event,projection(state),op.parameters)
            else:
                state=checked_step(event,state,call)
                assert state is not None
            if accept is None:
                service.probe(op)
                received=None
                effects=[]
                assert service.cached[op.identity][0] is True
            else:
                received,effects=service.apply(op)
                assert received==accept and not service.audit(effects)
            projected={k:v for k,v in projection(state).items() if k!="OCC"}
            assert service.snapshot()==projected
            trace.append({"event":event,"epoch":op.epoch,"accepted":received,
                          "effects":effects,"pending":sorted(state["pending"]),
                          "finished":sorted(state["finished"]),"cached_valid":sorted(state["validAtProbe"])})
        assert len(service.snapshot()["effected"])==1
    finally:
        service.close()
    return trace

structural_check()
goals=symbolic_checks()
finite=[explore(*pair) for pair in [(1,1,1),(1,1,2),(2,1,1),(2,2,1)]]
report={"z3_version":z.get_version_string(),"smt_checks":goals,"finite_instances":finite,
        "sqlite_handover_trace":replay()}
A.output.write_text(json.dumps(report,indent=2)+"\n")
print(f"SMT checks: {len(goals)}")
for config in finite:
    print({k:v for k,v in config.items() if k!="events"})
print("SQLite handover witness agrees with refinement")
