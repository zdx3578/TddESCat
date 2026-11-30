"""Independent replay of registered relation programs on source and held-out SDK inputs."""
from collections import Counter, defaultdict
from hashlib import sha256
import json

from scripts.v14_public_validation import semantic_digest


def nodes(tree):
    yield tree
    for child in tree["children"]:
        yield from nodes(child)


def logic(expr,values):
    if "var" in expr:
        return values.get(expr["var"])
    if "value" in expr:
        return expr["value"]
    parts = [logic(c,values) for c in expr["args"]]
    op=expr["op"]
    if op=="and":
        return False if False in parts else None if None in parts else True
    if op=="or":
        return True if True in parts else None if None in parts else False
    if None in parts:
        return None
    if op=="not":
        return not parts[0]
    if op=="eq":
        return parts[0]==parts[1]
    if op=="ite":
        return parts[1] if parts[0] else parts[2]
    return None


def guard_value(layout,observation,memberships):
    from tests.bench.v14_program_process import components
    frame=observation["frame"][-1]
    if memberships is None:
        memberships=components(frame)
    counts=Counter()
    for cells in memberships[1].values():
        if len(cells)*4>len(frame)*len(frame[0]):
            continue
        x0=min(x for x,y in cells); y0=min(y for x,y in cells)
        shape=sorted((x-x0,y-y0,frame[y][x]) for x,y in cells)
        counts[semantic_digest(shape)]+=1
    def atom(n):
        kind=n["kind"]
        if kind=="all":
            vals=[atom(k) for k in n["members"]]
            return False if False in vals else None if None in vals else True
        if kind=="available_action":
            return n["value"] in observation["available_actions"]
        if kind=="previous_action":
            return n["value"]==observation["action_input"]["id"]
        if kind=="color_present":
            return any(n["value"] in row for row in frame)
        if kind=="shape_count_at_least":
            return counts[n["shape"]]>=n["threshold"]
        return None
    if "guard_schema" in layout:
        return logic(layout["guard"],{k:atom(n) for k,n in layout["atoms"].items()})
    if "feature" in layout and "present" in layout:
        return (counts[layout["feature"]]>0)==layout["present"]
    return None


def activation_refs(public,sequence):
    from tests.bench.v14_program_process import read, verify
    policies=defaultdict(list)
    for path in sorted((public/"learning").glob("job-*/policy-publication.json")):
        activated=read(path)
        if not activated.get("policies"):
            continue
        corpus_path=path.parent/"policy-corpus.json"
        bundle_path=public/"publication"/(activated["publication"]+".json")
        manifest_path=path.parent/"input"/"manifest.json"
        if not all(f.is_file() for f in (corpus_path,bundle_path,manifest_path)):
            continue
        corpus,bundle=read(corpus_path),read(bundle_path)
        digest=sha256(manifest_path.read_bytes()).hexdigest()
        verify(activated["publication"]==sha256(bundle_path.read_bytes()).hexdigest() and
               bundle["input_sha256"]==activated["input_sha256"]==digest and bundle["source_programs"]==corpus["programs"],
               "Learned policy, E-Stitch publication and actual frozen corpus differ")
        compiled={c["definition_ref"] for c in bundle["calls"]}
        for p in activated["policies"]:
            body=p["body"]
            if body.get("structure_source")!="confirmed_task_trajectory" or not body.get("tree"):
                continue
            verify(set(body["definitions"])<=compiled and set(p["training"])<=set(corpus["events"]),
                   "Policy carries an unverified source definition or foreign training events")
            if not set(p["training"])<=set(sequence) or p["available_after"] not in sequence:
                continue
            # Episodes and uses retain source references across library compression.
            episodes=[e for e in corpus["episodes"] if e.get("body")==body["tree"] and
                      e.get("structure")==body["structure"] and e.get("events") and set(e["events"])<=set(p["training"])]
            if episodes:
                policies[p["publication"],p["definition"]].append((p,episodes,digest))
    return policies


def inspect_programs(public,sequence,state):
    from tests.bench.v14_program_process import read, verify, key
    from scripts.check_v13_process import public_response
    activations=activation_refs(public,sequence)
    if not activations:
        return
    families=defaultdict(set)
    for ref in sequence:
        event=read(public/"events"/(ref+".json"))
        if not event["action"]["id"]:
            continue
        name=event["command_ref"]+".json"
        decision=read(public/"decisions"/name)
        selected=decision.get("relation_policy") or {}
        if not selected or (selected.get("publication"),selected.get("definition")) not in activations:
            continue
        check=read(public/"checks"/name)
        feedback=check.get("relation_policy_feedback") or {}
        before=public_response(public,read(public/"events"/(event["before_ref"]+".json")))
        observation=public_response(public,event)
        for p,episodes,digest in activations.get((selected.get("publication"),selected.get("definition")),()):
            if selected["training"]!=p["training"] or ref in p["training"]:
                continue
            verify(p["available_after"] in sequence and sequence[p["available_after"]]<sequence[ref] and
                   all(sequence[x]<sequence[ref] for x in p["training"]) and
                   feedback.get("definition")==p["definition"] and feedback.get("event")==ref,
                   "Published program was used before its evidence or without a corresponding receipt")
            proof={"corpus":digest,"definition":p["definition"],"event":ref}
            tree=p["body"]["tree"]; all_nodes=list(nodes(tree)); kinds={n["kind"] for n in all_nodes}
            for name in ("corpus","published","adopted"):
                state.record("P36",name,proof)
            state.record("P34","source_ast",proof)
            task=(decision.get("public_relation_task") or {}).get("obligation") or {}
            if task.get("sought"):
                family=("observed_effect",*sorted({n.split("-",1)[0] for n in task["sought"]}))
            elif task.get("public_outcome") is not None:
                family=("public_outcome",task["public_outcome"])
            elif task.get("public_available"):
                family=("available_actions",)
            else:
                family=()
            if family:
                families[family].add(p["definition"])
            if len(families)>1 and len(set.union(*families.values()))>1:
                state.record("P34","two_task_families",dict(proof,targets=sorted(families)))
            if "RelationSequence" in kinds:
                state.record("P34","sequence",proof)
            contract=decision.get("public_relation_task") or {}
            if contract.get("action")==event["action"] and contract["action"]["id"] in before["available_actions"]:
                state.record("P36","step_control",proof)
            for context,branches in ((before,selected.get("branches",())),(observation,feedback.get("branches",()))):
                for choice in branches:
                    kind={"branch":"RelationBranch","repeat":"RelationRepeat"}.get(choice["control"])
                    if not kind:
                        continue
                    candidates=[n for n in all_nodes if n["kind"]==kind and
                             (not choice.get("guard_ref") or semantic_digest(n["children"][0])==choice["guard_ref"])]
                    layouts={key(n["children"][0]["layout"]):n["children"][0]["layout"] for n in candidates}
                    if len(layouts)!=1:
                        continue
                    layout=next(iter(layouts.values()))
                    truth=guard_value(layout,context,None)
                    if truth is None:
                        continue
                    verify(truth==choice["outcome"],"Original public guard disagrees with actual branch selection")
                    state.record("P34","public_guard",proof); state.record("P34",choice["control"],proof)
                    state.record("I12",choice["control"] if kind=="RelationBranch" else "loop",proof)
                    state.record("I12","heldout",proof)
                    if layout.get("synthesis")=="cvc5":
                        for name in ("heldout_replay","interpreter"):
                            state.record("I11",name,proof)
                        if len(layout.get("atoms",{}))>1:
                            state.record("I12","joint_guard",proof)
                        if any(a.get("kind")=="previous_action" for a in layout.get("atoms",{}).values()):
                            state.record("I12","history_guard",proof)
                    if kind=="RelationRepeat":
                        if not truth:
                            state.record("P34","loop_exit",proof)
                        if any("observed_bound" in n["layout"] for n in candidates) and choice["iteration"]>=0:
                            state.record("I12","observed_bound",proof)
            scope=feedback.get("claim_scope") or {}
            q=scope.get("ports",[])
            if q and any(any(v=="supported" for v in port["queries"].values()) for port in q):
                if any(v for v in scope["outputs"]):
                    state.record("P34","ports",proof)
