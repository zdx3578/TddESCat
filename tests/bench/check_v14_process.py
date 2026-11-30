"""Grade V14 process obligations from the original native public capture."""
from collections import Counter
import hashlib
import itertools
import json
from pathlib import Path
import re
import sys

from scripts.check_v13_process import public_response
from scripts.v14_public_validation import audit_game
from tddesc_tools.run import STATUS_EXIT, aggregate_status, append_status, write_json

PROCESS_IDS = ("P02", "P08", "I11.constraint_protocol", "frozen_interventions", "public_effect_discrimination",
               "restored_scientific_state")


def load(path):
    return json.loads(path.read_bytes())


def partition(frame):
    width = len(frame[0])
    colors = bytes(x for row in frame for x in row)
    labels = bytearray(3*len(colors))
    seen = set()
    sizes = []
    for root, color in enumerate(colors):
        if root in seen:
            continue
        stack = [root]
        seen.add(root)
        size = 0
        while stack:
            pos = stack.pop()
            size += 1
            labels[3*pos:3*pos+3] = root.to_bytes(2,"big") + bytes((color,))
            for q in (pos-width, pos+width, pos-1 if pos%width else -1, pos+1 if pos%width<width-1 else -1):
                if 0 <= q < len(colors) and q not in seen and colors[q] == color:
                    seen.add(q)
                    stack.append(q)
        sizes.append(size)
    return hashlib.sha256(labels).hexdigest(), sizes


def constraint_value(node, assignment):
    if "var" in node:
        return assignment[node["var"]]
    if "value" in node:
        return node["value"]
    op = node["op"]
    args = [constraint_value(a,assignment) for a in node["args"]]
    if op=="and":
        return all(args)
    if op=="or":
        return any(args)
    if op=="not":
        return not args[0]
    if op=="eq":
        return args[0]==args[1]
    if op=="le":
        return args[0]<=args[1]
    if op=="ge":
        return args[0]>=args[1]
    if op=="add":
        return sum(args)
    raise ValueError("Unsupported resource constraint operation")


def check_resource(result, event):
    if not result or "input" not in result:
        return None
    scope, query = result["requested_scope"], result["input"]
    if scope["protocol"]!="compute/v2" or scope["operation"]!="solve" or scope["evidence_cutoff"]!=event["before_ref"]:
        raise ValueError("Constraint result belongs to another public prefix")
    if result["execution_status"]!="completed" or result["semantic_status"]=="unknown":
        if result.get("value") and result["value"].get("status") in ("sat","unsat"):
            raise ValueError("Unqualified compute result claims a definite answer")
        return "unknown"
    types, assertions = query["variables"], query["assertions"]
    constants = {}
    def bound(node):
        if node.get("op")=="and":
            for a in node["args"]:
                bound(a)
        if node.get("op")=="eq":
            a,b=node["args"]
            if "var" in a and b.get("sort")=="Int":
                constants[a["var"]]=b["value"]
    for clause in assertions:
        bound(clause)
    if not types or set(types)!=set(constants) or any(t!="Int" for t in types.values()):
        return None
    sat = all(constraint_value(clause,constants) for clause in assertions)
    answer = result["value"]["status"]
    if answer!=("sat" if sat else "unsat") or result["covered_scope"]!=scope:
        raise ValueError("Resource proof contradicts its actual bound integer assignment")
    if sat and {n:int(v) for n,v in result["value"]["model"].items()}!=constants:
        raise ValueError("Returned resource witness differs from the public action input")
    return answer


def observe(public, log=None):
    source = load(public/"arc-source.json")
    if source["environment"]!="official_offline_http":
        raise ValueError("Expected original SDK receipts")
    game = source["game_id"]
    report = audit_game(public,game)
    events = sorted((load(p) for p in (public/"events").glob("*.json")), key=lambda r:r["sequence"])
    commands = sorted((load(p) for p in (public/"commands").glob("*.json")), key=lambda r:r["sequence"])
    palette, sizes, totals, missing_regions = set(), set(), Counter(), []
    solver_results, contrasts = [], []
    for event in events:
        response = public_response(public,event)
        file = public/"grounding"/(event["event_id"]+".json")
        grounding = load(file) if file.is_file() else {}
        frames = grounding.get("frames",[])
        if len(frames)!=len(response["frame"]) or any("members_sha256" not in r for r in frames):
            missing_regions.append(event["event_id"])
        else:
            if grounding["response_blob"]!=event["response_blob"]:
                raise ValueError("Partition was computed for a different receipt")
            for i,(frame,stored) in enumerate(zip(response["frame"],frames,strict=True)):
                observed, components = partition(frame)
                if (stored["frame"]!=i or stored["shape"]!=[len(frame),len(frame[0])] or
                        stored["members_sha256"]!=observed or stored["regions"]!=len(components)):
                    raise ValueError("Published membership differs from independent pixel flood fill")
                palette.update(itertools.chain.from_iterable(frame))
                sizes.add((len(frame),len(frame[0])))
                totals.update(frames=1,components=len(components),single_pixels=components.count(1))
        if not event["action"]["id"]:
            continue
        decision=load(public/"decisions"/(event["command_ref"]+".json"))
        proof=decision.get("resource_constraint_proof") or {}
        stages=[check_resource(proof.get(k),event) for k in ("feasible","counterexample")]
        if any(stages):
            outcome = proof["status"]
            if (outcome=="proven" and stages!=["sat","unsat"] or outcome=="refuted" and stages!=["sat","sat"]
                    or outcome=="empty_premise" and stages[0]!="unsat"):
                raise ValueError("Control feasibility differs from the individual solver results")
            solver_results.append({"event":event["event_id"],"stages":stages,"outcome":outcome})
        check=load(public/"checks"/(event["command_ref"]+".json"))
        for q in (check.get("question_settlement") or {}).get("questions",[]):
            if q["reason"]=="distinguished_predictions":
                contrasts.append((event["event_id"],q["queries"]))
    routes = Counter()
    audit_log = log and log.is_file()
    if audit_log:
        for verb,path in re.findall(r'"(GET|POST) ([^ ]+) HTTP/',log.read_text(errors="replace")):
            if verb=="POST":
                if not re.fullmatch(r"/api/(scorecard/(open|close)|cmd/(RESET|ACTION[1-7]))",path):
                    raise ValueError("Undeclared public POST route")
                routes[path]+=1
    transmitted=Counter(r["path"] for r in commands if r["completion"] in ("confirmed","outcome_unknown","sent"))
    terminal=[r["completion"] for r in commands]
    unknown=[r for r in commands if r["completion"] in ("sent","outcome_unknown")]
    if unknown and any(r["sequence"]>unknown[0]["sequence"] and r["kind"] in ("action","reset")
                       and r["completion"]!="explicit_rejection" for r in commands):
        raise ValueError("A command was sent after an unknown intervention outcome")
    if audit_log and any(count>transmitted[path] for path,count in routes.items()):
        raise ValueError("Service received more HTTP requests than the sender recorded")
    reads = {r["event"]:r for r in report["obligation_ledger"]}
    exact_revisions=[r for r in report["P45_confirmed_revisions"] if r["counterexample"] in dict(contrasts)
                     and r["new_action"]!=reads[r["counterexample"]]["action"]]
    return {
        "P02":(bool(audit_log and routes==transmitted and unknown and "explicit_rejection" in terminal),
               {"confirmed":report["ordinary_actions"],"lifecycle":dict(Counter(terminal)),"transport_counts":dict(routes)}),
        "P08":(bool(totals["frames"] and totals["single_pixels"] and not missing_regions),
               {"coverage":dict(totals),"shapes":sorted(sizes),"colors":sorted(palette),"missing":missing_regions}),
        "I11.constraint_protocol":({"proven","refuted","unknown","empty_premise"}<={r["outcome"] for r in solver_results},
                                   {"resource_proofs":solver_results}),
        "frozen_interventions":(bool(report["P46_current_ledger"] and report["assessed_queries"]),
                                {"events":report["event_ids"],"assessed":report["assessed_queries"]}),
        "public_effect_discrimination":(bool(exact_revisions),{"contrasts":contrasts,"revision_and_next_use":exact_revisions}),
        "restored_scientific_state":(bool(report["resumed_ledgers"]),{"confirmed_resumptions":report["resumed_ledgers"]}),
    }


def main(config,run):
    from tests.bench.check_real_public import main as capture
    code = capture(config,run)
    measured=lambda: {r["id"]:r["status"] for r in map(json.loads,(run/"grade/assertions.jsonl").read_text().splitlines())}
    if code in (0,4):
        evidence=observe(run/"public",run/"grade/environment.log")
        for key,(passed,witnesses) in evidence.items():
            path="grade/"+key+".json"
            write_json(run/path,witnesses)
            append_status(run,key,"PASS" if passed else "UNCOVERED",[path,"public/arc-source.json","public/native-access.json"],
                          None if passed else "missing_required_original_public_observations")
    else:
        existing=measured()
        for key in PROCESS_IDS:
            if key not in existing:
                append_status(run,key,"NOT_RUN",[],"public_capture_did_not_complete")
    return STATUS_EXIT[aggregate_status(measured().values())]


if __name__=="__main__":
    raise SystemExit(main(*(Path(s).resolve() for s in sys.argv[1:])))
