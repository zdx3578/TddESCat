"""Enumerate recorded sequential contracts and read actual public goal actions."""
from collections import defaultdict
from hashlib import sha256
import json

from scripts.check_v13_process import public_response
from scripts.v14_public_validation import semantic_digest
from tests.bench.v14_program_process import components, public_context, verify

IDS=("P37","P38","P39")


def key(v):
    return json.dumps(v,sort_keys=True,separators=(",",":"))


def finite_composition(body):
    starts=set(map(key,body["starts"]))
    middle=set(map(key,body["intermediates"]))
    left,right=defaultdict(set),defaultdict(set)
    for a,m,refs in body["left"]:
        verify(key(a) in starts and key(m) in middle,"Step exceeds its original interface")
        left[key(a)].add(key(m))
    for m,z,refs in body["right"]:
        verify(key(m) in middle,"Unbound intermediate state or observation")
        right[key(m)].add(key(z))
    left_known,left_failed,right_known,right_failed=[set(map(key,body[n])) for n in
        ("left_covered","left_failed","right_covered","right_failed")]
    pairs,ready,blocked,unresolved=set(),set(),{},{}
    for a in starts:
        unknown=left[a]-right_known
        bad={m for m in left[a] if m in right_known and not right[m] or m in right_failed}
        if bad: blocked[a]=bad
        if unknown: unresolved[a]=unknown
        if a in left_known and left[a] and not bad and not unknown and a not in left_failed:
            ready.add(a)
        pairs.update((a,z) for m in left[a] for z in right[m])
    def dictionary(rows):
        return {key(a):set(map(key,ms)) for a,ms in rows}
    verify(pairs=={(key(a),key(z)) for a,z in body["successors"]} and ready==set(map(key,body["ready"]))
           and dictionary(body["blocked"])==blocked and dictionary(body["unresolved"])==unresolved,
           "Sequential control eliminated a successor, unsupported intermediate binding or failed branch")
    interface = body.get("interface")
    if interface is not None:
        goal = set(map(key, interface["goal"]))
        exact = starts == left_known and not left_failed
        failure = "uncovered_required_output" if exact else "open_prefix"
        missing = {(a, z, frozenset(left[a]), failure) for a, z in pairs if z not in goal}
        actual = {(key(row["input"]), key(row["output"]), frozenset(map(key, row["via"])), row["reason"])
                  for row in interface["absent"]}
        verify(actual == missing and interface["exact"] is exact,
               "The composed interface lost a required terminal response or promoted an open prefix")
    return {"joined":bool(pairs),"multiple":any(sum(x==a for x,_ in pairs)>1 for a in starts),
            "empty":any(not left[a] or any(m in right_known and not right[m] for m in left[a]) for a in starts),
            "blocked":bool(blocked or left_failed),"unknown":bool(unresolved)}


def local_goal(query,response):
    frame=response["frame"][-1]; kind=query["kind"]
    if kind=="observed_context":
        return public_context(response)==query["context"]
    if kind not in ("role_output","solid_rectangle","template_membership"):
        return None
    _, groups=components(frame)
    shapes=[sorted((x,y,frame[y][x]) for x,y in cells) for cells in groups.values()]
    if kind=="role_output":
        return sorted(map(tuple,query["role"])) in shapes
    if kind=="solid_rectangle":
        x,y,u,v=query["box"]; color=query["color"]
        return [(i,j,color) for i in range(x,u+1) for j in range(y,v+1)] in shapes
    def template(shape):
        x0=min(x for x,_,_ in shape); y0=min(y for _,y,_ in shape)
        return semantic_digest([[x-x0,y-y0,c] for x,y,c in shape])
    return (query["template"] in {template(s) for s in shapes})==query["present"]


def observe(public, audited, program):
    evidence={k:defaultdict(list) for k in IDS}
    def record(id,kind,ref):
        examples=evidence[id][kind]
        if len(examples)<8: examples.append(ref)
    inputs=sorted((json.loads(p.read_bytes()) for p in (public/"events").glob("*.json")),key=lambda e:e["sequence"])
    by_ref={e["event_id"]:e for e in inputs}
    definitions={}
    for row in audited["obligation_ledger"]:
        for port in row.get("verified_ports",()):
            definitions.setdefault(port["version"],set()).update(port["reads"])
    for file in sorted((public/"learning/operations").glob("*.json")):
        raw=file.read_bytes(); d=json.loads(raw)
        if d.get("family")!="composition" or d.get("status") in ("omitted_size","sample_limit"):
            continue
        b=d["body"]
        verify(sha256(raw).hexdigest()==file.stem and d["cutoff"] in by_ref and b["consumer"]=="finite_policy_certificate",
               "Invalid original finite-policy receipt")
        deps=b["dependencies"]
        known=set()
        for value in deps:
            if value in by_ref: known.add(value)
            known.update(definitions.get(value,()))
        if not known or any(by_ref[r]["sequence"]>by_ref[d["cutoff"]]["sequence"] for r in known):
            continue
        for tag,ok in finite_composition(b).items():
            if ok: record("P37",tag,{"operation":file.stem,"cutoff":d["cutoff"],"events":sorted(known)})
    prior=None; prepared={}; role_scopes={}
    for e in inputs:
        after=public_response(public,e); ref=e["event_id"]
        if not e["action"]["id"] or prior is None:
            prepared.clear();role_scopes.clear();prior=after;continue
        name=e["command_ref"]+".json"; prefix=e["before_ref"]
        dec=json.loads((public/"decisions"/name).read_bytes()); chk=json.loads((public/"checks"/name).read_bytes())
        arbitration=dec.get("task_arbitration") or {}
        offers=dec.get("goal_producers") or {}
        goal_by_id={}
        for g in offers.get("goals",()):
            verify(offers["before_ref"]==prefix and g["relation"]=="public_advancement" and
                   all(r in by_ref and by_ref[r]["sequence"]<e["sequence"] for r in g["reads"]),
                   "Goal producer read beyond the public prefix")
            goal_by_id[g["definition"]]=g
        same=defaultdict(set)
        for p in offers.get("alternatives",()):
            verify(p["definition"] in goal_by_id and p["action"]["id"] in prior["available_actions"] and
                   all(r in by_ref and by_ref[r]["sequence"]<e["sequence"] for r in p["reads"]),
                   "Candidate lost the goal, binding or frozen reads")
            same[p["definition"]].add(p["kind"])
        for group in same.values():
            if group=={"atom","program"}: record("P38","shared_producers",ref)
        selected=arbitration.get("choice",{})
        prog=dec.get("program") or {}
        forecast=prog.get("goal") or {}; regression=forecast.get("regression") or {}; binding=regression.get("binding") or {}
        g=goal_by_id.get(binding.get("definition"))
        if (g and selected.get("source")=="program" and selected.get("action")==e["action"] and
            regression.get("missing") and forecast.get("steps") and forecast["steps"][0]["action"]==e["action"] and
            any(p.get("consumer")=="program" for p in dec.get("adopted_proofs",())) and
            local_goal(g["preparation"],prior) is False and local_goal(g["preparation"],after) is True and
            prior["levels_completed"]==after["levels_completed"]):
            prepared[g["definition"]]=ref
            record("P38","regressed_preparation",ref)
        note=dec.get("policy") or {}; g=note.get("goal") or {}
        fact=(chk.get("policy") or {}).get("public_goal_feedback")
        if fact and g.get("relation")=="public_advancement":
            advance=after["state"]=="WIN" or after["levels_completed"]>prior["levels_completed"]
            verify(fact["scope"]==g["definition"] and fact["event"]==ref and fact["action"]==e["action"] and
                   fact["observed_advance"]==advance and fact["terminal"]==after["state"],"Goal feedback disagrees with official progress")
            read=local_goal(g["preparation"],prior)
            if note["operation"]=="apply_public_goal_producer":
                verify(e["action"]==g["goal_action"] and fact["query_status"]==
                       ("public_goal_observed" if advance else "no_immediate_advancement"),"Local preparation claimed an official outcome")
                if read and selected.get("source")=="public_goal":
                    if g["definition"] in prepared:
                        record("P38","confirmed_subgoal_consumption",[prepared[g["definition"]],ref])
                    record("P39","actual_progress" if advance else "local_only",ref)
            elif note["operation"] in ("regress_public_endpoint","regress_public_goal","repair_program_interface"):
                local=local_goal(g["preparation"],after)
                boundary=(prior["guid"]!=after["guid"] or prior["levels_completed"]!=after["levels_completed"] or
                          after.get("full_reset") is True or len(prior["frame"][-1])!=len(after["frame"][-1]) or
                          len(prior["frame"][-1][0])!=len(after["frame"][-1][0]))
                if boundary and "binding_window" in fact:
                    verify(fact["query_status"]=="preparation_unknown","Old role was accepted in another scene")
                    record("P39","unresolved_role",ref)
                elif not boundary and local is not None:
                    verify(fact["query_status"]==("preparation_observed" if local else "preparation_absent"),
                           "Actual bound goal differs from raw public frame")
                    if local and read is False: prepared[g["definition"]]=ref
                    record("P39","rebound_query",ref)
            new=(key(e["action"]),key(g["preparation"]))
            old=role_scopes.get(g["definition"])
            if old and old[1]!=new and old[0]==prefix and selected.get("source") in ("public_goal","program"):
                record("P39","confirmed_replan",[old[0],ref])
            role_scopes[g["definition"]]=(ref,new)
        prior=after
    needed={"P37":("joined","multiple","empty","blocked","unknown","three_preimages","global_assignment"),
            "P38":("shared_producers","regressed_preparation","confirmed_subgoal_consumption"),
            "P39":("actual_progress","local_only","unresolved_role","rebound_query","confirmed_replan")}
    if program["P12"][0]: record("P37","three_preimages",program["P12"][1]["examples"])
    if program["P14"][0]: record("P37","global_assignment",program["P14"][1]["examples"])
    return {k:(all(evidence[k].get(n) for n in checks),{"required":checks,"observed":dict(evidence[k]),
               "missing":[n for n in checks if not evidence[k].get(n)]}) for k,checks in needed.items()}
