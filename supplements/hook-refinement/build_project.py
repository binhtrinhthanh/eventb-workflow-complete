"""Generate a source-only Rodin refinement of the repository's Resource machine."""
import argparse
from copy import deepcopy
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET
import zipfile

NS = "org.eventb.core."
VARIABLES = ("pending", "finished", "validAtProbe")

def child(parent, kind, key, **attrs):
    return ET.SubElement(parent, NS + kind,
                         {"name": key, **{NS + k: str(v) for k, v in attrs.items()}})

def write(root, path):
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)

def predicate(parent, kind, label, body):
    child(parent, kind, label, label=label, predicate=body, theorem="false")

def action(event, variable, expression):
    child(event, "action", variable, label=variable,
          assignment=f"{variable} ≔ {expression}")

def event(machine, name, refining=None, convergence=0):
    node = child(machine, "event", name, label=name,
                 convergence=convergence, extended="false")
    if refining is not None:
        child(node, "refinesEvent", "abstract", target=refining)
    return node

def build(repo, output):
    source = repo / "proof" / "SharedWorkflow"
    project = output / "SharedWorkflowHooks"
    project.mkdir(parents=True, exist_ok=True)
    for filename in ("Pool.buc", "Resource.bum"):
        shutil.copyfile(source / filename, project / filename)
    xml = ET.parse(source / ".project")
    xml.find("name").text = project.name
    xml.write(project / ".project", encoding="utf-8", xml_declaration=True)
    abstract = ET.parse(source/"Resource.bum").getroot()
    by_event = {e.attrib[NS+"label"]:e for e in abstract.findall(NS+"event")}

    context = ET.Element(NS+"contextFile", {"version":"3",NS+"configuration":NS+"fwd"})
    child(context,"extendsContext","base",target="Pool")
    child(context,"carrierSet","occurrences",identifier="OCC")
    for name in ("reqOf","epochOf"):
        child(context,"constant",name,identifier=name)
    for label,body in (
        ("finite_occurrences","finite(OCC)"),
        ("request_binding","reqOf ∈ OCC → REQ"),
        ("epoch_binding","epochOf ∈ OCC → {0, 1}"),
    ):
        predicate(context,"axiom",label,body)
    write(context,project/"HookCalls.buc")

    machine=ET.Element(NS+"machineFile",{"version":"5",NS+"configuration":NS+"fwd"})
    child(machine,"refinesMachine","base",target="Resource")
    child(machine,"seesContext","calls",target="HookCalls")
    for node in abstract.findall(NS+"variable"):
        machine.append(deepcopy(node))
    for name in VARIABLES:
        child(machine,"variable",name,identifier=name)
    for label,body in (
        ("pending_type","pending ⊆ OCC"),
        ("finished_type","finished ⊆ OCC"),
        ("phase_disjoint","pending ∩ finished = ∅"),
        ("cache_domain","validAtProbe ⊆ pending"),
    ):
        predicate(machine,"invariant",label,body)
    child(machine,"variant","hook_steps",
          expression="((OCC ∖ (pending ∪ finished)) × {0}) ∪ ((OCC ∖ finished) × {1})")

    initial = event(machine,"INITIALISATION")
    for node in by_event["INITIALISATION"].findall(NS+"action"):
        initial.append(deepcopy(node))
    for name in VARIABLES:
        action(initial,name,"∅")

    for label,node in by_event.items():
        if label in {"INITIALISATION","Execute"}:
            continue
        copied = event(machine,label,label)
        for part in node:
            copied.append(deepcopy(part))

    exec_event=by_event["Execute"]
    base_guards=[node.attrib[NS+"predicate"] for node in exec_event.findall(NS+"guard")]
    execute_guard=" ∧ ".join(f"({g})" for g in base_guards)
    for label,positive in (("ValidateExecuteOK",True),("ValidateExecuteFail",False),
                           ("ApplyExecuteOK",True),("ApplyExecuteReject",False)):
        validate=label.startswith("Validate")
        accepted=label=="ApplyExecuteOK"
        node=event(machine,label,"Execute" if accepted else None,
                   convergence=0 if accepted else 1)
        for param in ("o","r","v"):
            child(node,"parameter",param,identifier=param)
        predicate(node,"guard","occurrence_type","o ∈ OCC")
        predicate(node,"guard","request_binding","r = reqOf(o)")
        predicate(node,"guard","epoch_binding","v = epochOf(o)")
        predicate(node,"guard","phase","o ∉ pending ∪ finished" if validate else "o ∈ pending")
        if accepted:
            for guard in exec_event.findall(NS+"guard"):
                node.append(deepcopy(guard))
            for effect in exec_event.findall(NS+"action"):
                node.append(deepcopy(effect))
        else:
            predicate(node,"guard","observed_guard",
                      f"({execute_guard})" if positive else f"¬({execute_guard})")
        if validate:
            action(node,"pending","pending ∪ {o}")
            if positive:
                action(node,"validAtProbe","validAtProbe ∪ {o}")
        else:
            action(node,"pending","pending ∖ {o}")
            action(node,"finished","finished ∪ {o}")
            action(node,"validAtProbe","validAtProbe ∖ {o}")
    write(machine,project/"ResourceHooks.bum")
    with zipfile.ZipFile(output/"SharedWorkflowHooks_Rodin_Source.zip","w",zipfile.ZIP_DEFLATED) as archive:
        for f in sorted(project.iterdir()):
            archive.write(f,Path(project.name)/f.name)
    return project

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("repo",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    print(build(a.repo,a.output))
