"""Use the unchanged workflow scheduler with a queue-specific model and adapter."""
import argparse
import collections
import itertools
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("repository", type=Path)
parser.add_argument("buggy", type=Path, help="Absolute path to built historical Python")
parser.add_argument("fixed", type=Path, help="Absolute path to built historical Python")
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
sys.path.insert(0, str(args.repository.resolve() / "code"))
import scheduling
from eventb import Model, NS

ACTIONS = {"Register": (), "Publish": ("Register",),
           "Cancel": ("Register",), "Resume": ("Publish",)}
REVISIONS = {"buggy": "40c0ce472e560ba9514300e800e4be020931a45f",
             "fixed": "22506d24ee1a82fc9e5d268645113d1256114072"}

def build_model(path):
    machine = ET.Element(NS + "machineFile")
    for name in ("waiting", "published", "delivered", "cancelled"):
        ET.SubElement(machine, NS + "variable", {NS + "identifier": name})
    declarations = [
        ("INITIALISATION", [], ["waiting ≔ 0", "published ≔ 0",
                                 "delivered ≔ 0", "cancelled ≔ 0"]),
        ("Register", ["waiting = 0"], ["waiting ≔ 1"]),
        ("Publish", ["published = 0"], ["published ≔ 1"]),
        ("Cancel", ["waiting = 1", "cancelled = 0", "delivered = 0"],
         ["cancelled ≔ 1", "waiting ≔ 0"]),
        ("Resume", ["waiting = 1", "published = 1", "cancelled = 0"],
         ["delivered ≔ 1", "waiting ≔ 0"]),
    ]
    for name, guards, updates in declarations:
        event = ET.SubElement(machine, NS + "event", {NS + "label": name})
        for i, guard in enumerate(guards):
            ET.SubElement(event, NS + "guard", {NS + "label": str(i), NS + "predicate": guard})
        for update in updates:
            ET.SubElement(event, NS + "action", {NS + "assignment": update})
    ET.indent(machine)
    ET.ElementTree(machine).write(path, encoding="utf-8", xml_declaration=True)
    return Model(path)

def fixture(_size):
    operations = {(0, name): scheduling.Operation(0, name, name) for name in ACTIONS}
    predecessors = {}
    for name, dependencies in ACTIONS.items():
        predecessors[0, name, "probe"] = {(0, other, "apply") for other in dependencies}
        predecessors[0, name, "apply"] = {(0, name, "probe")}
    return operations, predecessors

def application_order(schedule):
    seen = set()
    for hook in schedule:
        assert hook not in seen and GRAPH[hook] <= seen
        seen.add(hook)
    assert seen == GRAPH.keys()
    return [name for _, name, phase in schedule if phase == "apply"]

def exhaustive_applications():
    return [order for order in itertools.permutations(ACTIONS)
            if all(order.index(before) < order.index(after) for after, pred in ACTIONS.items()
                   for before in pred)]

def run_revision(executable, orders, role):
    executable = executable.resolve()
    result = subprocess.run([str(executable), "-E", "-s", str(HERE / "replay_queue.py")],
                            cwd=executable.parent, text=True, input=json.dumps(orders),
                            check=True, capture_output=True, timeout=120)
    output = json.loads(result.stdout)
    assert Path(output["asyncio"]).resolve().is_relative_to(executable.parent)
    assert REVISIONS[role] in executable.parent.name
    return output

def summarize(replays, blocks):
    methods = {}
    for method in ("model_conflicts", "random"):
        rows = []
        for name, seed, start, end in blocks:
            if name != method:
                continue
            orders = replays[start:end]
            first = next((j for j, row in enumerate(orders, 1) if row["violation"]), None)
            rows.append({"seed": seed, "first_detection": first,
                         "faulting_replays": sum(row["violation"] for row in orders)})
        methods[method] = {"detected_suites": {str(b): sum(r["first_detection"] is not None
                                     and r["first_detection"] <= b for r in rows)
                                     for b in (1, 2, 4, 8, 16)},
                           "faulting_replays": sum(r["faulting_replays"] for r in rows),
                           "rows": rows}
    return methods

args.output.mkdir(parents=True, exist_ok=True)
commit = subprocess.check_output(["git", "-C", str(args.repository), "rev-parse", "HEAD"], text=True).strip()
assert commit == "52a229fb53e661bcc6720c71f6f14baa847133d5"
model = build_model(args.output / "Queue_scheduler_model.xml")
operations, GRAPH = fixture(1)
goals = scheduling.extract_objectives(model, operations, GRAPH)
orders = exhaustive_applications()
directed_count = len(orders)
blocks = []
with patch.object(scheduling, "fixture", fixture):
    for method in ("model_conflicts", "random"):
        for seed in range(50):
            suite, stats = scheduling.build_suite(method, 1, 2, seed, 16, model)
            assert len(suite) == 16
            start = len(orders)
            orders.extend(application_order(schedule) for schedule in suite)
            blocks.append((method, seed, start, len(orders)))

details = {}
for role, exe in (("buggy", args.buggy), ("fixed", args.fixed)):
    output = run_revision(exe, orders, role)
    traces = output["replays"]
    assert [r["order"] for r in traces] == [list(o) for o in orders]
    assert all(trace["violation"] == (role == "buggy" and
               trace["order"] == ["Register","Publish","Cancel","Resume"]) for trace in traces)
    details[role] = {"revision": REVISIONS[role], "runtime": output["runtime"],
                     "directed": traces[:directed_count],
                     "methods": summarize(traces, blocks)}
    (args.output / (role + "_traces.json")).write_text(json.dumps(output, indent=2))

summary = {"artifact_commit": commit, "seeds": 50, "budget": 16,
           "legal_application_orders": directed_count,
           "target_pairs": [[g["a"][1], g["b"][1]] for g in goals],
           "revisions": details}
(args.output / "summary.json").write_text(json.dumps(summary, indent=2))
for role, item in details.items():
    print(role, [(k, v["detected_suites"], v["faulting_replays"])
                 for k,v in item["methods"].items()])
