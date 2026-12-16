"""Grade V14 process obligations from the original native public capture."""
from collections import Counter
import hashlib
import itertools
import json
from pathlib import Path
import argparse

from scripts.check_v13_process import public_response
from scripts.v14_public_validation import audit_game
from tddesc_tools.run import M1_PROCESS_IDS, STATUS_EXIT, aggregate_status, append_status, write_json

def load(path):
    if path.parent.name == "checks":
        from scripts.v14_public_prefix import read_public_check
        return read_public_check(path.parent.parent, path.name)
    return json.loads(path.read_bytes())


def partition(frame, *, with_boundaries=False):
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
    membership=hashlib.sha256(labels).hexdigest()
    if not with_boundaries:
        return membership,sizes
    owners=[int.from_bytes(labels[i:i+2],"big") for i in range(0,len(labels),3)]
    edges=Counter()
    for i,root in enumerate(owners):
        y,x=divmod(i,width)
        perimeter=int(x==0)+int(x+1==width)+int(y==0)+int(y+1==len(frame))
        if perimeter:
            edges[-1,root]+=perimeter
        for j in (i+1 if x+1<width else i,i+width if y+1<len(frame) else i):
            if owners[j]!=root:
                edges[tuple(sorted((root,owners[j])))]+=1
    payload="".join(f"{a},{b},{n}\n" for (a,b),n in sorted(edges.items())).encode()
    return membership,sizes,hashlib.sha256(payload).hexdigest(),sum(a!=-1 for a,_ in edges)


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


def process_grade(passed, details):
    if details.get("failures"):
        return "FAIL", "independent_verifier_rejected_original_evidence"
    if passed:
        return "PASS", None
    return "UNCOVERED", "missing_required_original_public_observations"


def observe(public, log=None, *, boundaries=None):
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
        if len(frames)!=len(response["frame"]) or any("members_sha256" not in r or "boundary_sha256" not in r for r in frames):
            missing_regions.append(event["event_id"])
        else:
            if grounding["response_blob"]!=event["response_blob"]:
                raise ValueError("Partition was computed for a different receipt")
            for i,(frame,stored) in enumerate(zip(response["frame"],frames,strict=True)):
                observed, components, border, adjacent = partition(frame,with_boundaries=True)
                if (stored["frame"]!=i or stored["shape"]!=[len(frame),len(frame[0])] or
                        stored["members_sha256"]!=observed or stored["regions"]!=len(components) or
                        stored["boundary_sha256"]!=border or stored["shared_boundaries"]!=adjacent):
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
    unknown = [r for r in commands if r["completion"] in ("sent","outcome_unknown")]
    contrast_queries = {}
    for ref, queries in contrasts:
        contrast_queries.setdefault(ref,set()).update(queries)
    exact_revisions = [r for r in report["revision_followups"]
                       if r["old_query"] in contrast_queries.get(r["counterexample"],())]
    results = {
        "P08":(bool(totals["frames"] and totals["single_pixels"] and not missing_regions),
               {"coverage":dict(totals),"shapes":sorted(sizes),"colors":sorted(palette),"missing":missing_regions,
                "failures":[dict(event=ref,reason="confirmed_frame_partition_missing") for ref in missing_regions]}),
        "I11.constraint_protocol":({"proven","refuted","unknown","empty_premise"}<={r["outcome"] for r in solver_results},
                                   {"resource_proofs":solver_results}),
        "frozen_interventions":(bool(report.get("independently_closed_interventions",report["P46_current_ledger"]) and report["assessed_queries"]),
                                {"events":report["event_ids"],"assessed":report["assessed_queries"]}),
        "public_effect_discrimination":(bool(exact_revisions),{"contrasts":contrasts,"revision_and_next_use":exact_revisions}),
    }
    from tests.bench.v14_evidence_process import original_claims
    from tests.bench.v14_program_process import observe as program_observe, M1_IDS
    results.update(original_claims(public,report,events))
    if results["P07"][0] and not unknown:
        results["P07"] = (False, {**results["P07"][1],"missing":"actual_ambiguous_transport_without_duplicate_send"})
    details=program_observe(public,audited=report)
    results.update((k,details[k]) for k in M1_IDS)
    if boundaries is None:
        from tests.bench.v14_public_boundaries import Receipts, combined, session_observations
        from tddesc_tools.contracts import Contracts
        from tddesc_tools.isolation import validate_public_access
        measured = {}
        access = public / "native-access.json"
        if access.is_file() and (public.parent/"private/native-access.json").is_file():
            policy = load(access)
            validate_public_access(policy, public=public)
            measured[str(public)] = session_observations(Receipts(public.parent), game, log, policy,
                                                         Contracts(Path(__file__).resolve().parents[2]/"protocol/v1"))
        boundaries = combined(measured, {"scope":"this recorded session"})
    results.update(boundaries)
    for name,requirements in (
        ("competing_mechanisms",("P19","P20","P24","public_effect_discrimination")),
        ("inherited_exact_computation",("P10","P11","I03","I05","I06")),
        ("association_kernel",("P13","P14","P15","P16","P17"))):
        missing=[k for k in requirements if not results[k][0]]
        failures=[dict(requirement=k,failures=results[k][1]["failures"]) for k in requirements if results[k][1].get("failures")]
        results[name]=(not missing and not failures,{"requires":list(requirements),"missing":missing,"failures":failures})
    feedback=[]
    for e in events:
        if not e["action"]["id"]:
            continue
        filename=e["command_ref"]+".json"
        decision=load(public/"decisions"/filename)
        checked=load(public/"checks"/filename)
        program=checked.get("program") or {}
        proofs=[p["query_ref"] for p in decision.get("adopted_proofs",()) if p["consumer"]=="program"]
        facts={r["query_ref"]:r for r in checked.get("effect_query_checks",()) if r.get("query_ref")}
        if proofs and program:
            feedback.append({"event":e["event_id"],"outcomes":sorted({facts[q]["status"] for q in proofs}),
                             "continued":bool(program.get("observation_obligation"))})
    outcomes={r for e in feedback for r in e["outcomes"]}
    results["program_query_feedback"]=({"refuted","supported","unknown"}<=outcomes and any(e["continued"] for e in feedback),
                                       {"confirmed_use":feedback})
    if set(results)!=set(M1_PROCESS_IDS):
        raise ValueError("Registered M1 obligations differ from the active independent checks")
    return results


def main(config, run, *, existing_only=False, campaign=None):
    from jsonschema.exceptions import ValidationError
    from tests.bench.check_real_public import main as capture
    from tests.bench.v14_public_boundaries import recorded_boundaries
    from tddesc_tools.isolation import NativeAccessUnavailable
    from tddesc_tools.run import read_task, runtime_paths
    from tddesc_tools.suite import learning_build_identity

    root = Path(__file__).resolve().parents[2]
    task = read_task(config)
    ids = ("P01", "public_learning_loop", *M1_PROCESS_IDS)
    (run/"grade").mkdir(parents=True, exist_ok=True)
    assertions = run/"grade/assertions.jsonl"
    if existing_only and assertions.exists():
        raise ValueError("Existing-only adjudication requires a fresh output directory")
    code = None if existing_only else capture(config, run)
    signed = run/"grade/source-identity.json"
    boundaries = {}
    evidence = {}
    statuses = {}

    def record_error(members, name, exc):
        path = f"grade/{name}.json"
        write_json(run/path, {"type":type(exc).__name__, "message":str(exc)})
        status = "BLOCKED" if isinstance(exc, NativeAccessUnavailable) else "FAIL"
        for member in members:
            statuses[member] = (status,[path],"original_evidence_verification_error")

    errors = (OSError, ValueError, KeyError, TypeError, AssertionError, RuntimeError, ValidationError)
    try:
        build = load(signed) if signed.is_file() and not existing_only else learning_build_identity(root,runtime_paths(root))
        boundaries = recorded_boundaries(root,task,run,build,extra_campaign=campaign,current_session=not existing_only)
        for key,(passed,details) in boundaries.items():
            path = f"grade/{key}.json"
            write_json(run/path,details)
            status,reason = process_grade(passed,details)
            statuses[key] = (status, [path,*details["evidence_refs"]], reason)
    except errors as exc:
        record_error(("P02","P22"), "original-boundary-verification-error", exc)

    if code in (0,4):
        try:
            # A boundary-specific failure is already recorded independently.
            evidence = observe(run/"public", boundaries=boundaries or {k:(False,{}) for k in ("P02","P22")})
        except errors as exc:
            record_error((key for key in M1_PROCESS_IDS if key not in statuses),"process-verification-error",exc)
    for key,(passed,details) in evidence.items():
        if key not in statuses:
            path = f"grade/{key}.json"
            write_json(run/path,details)
            status,reason = process_grade(passed,details)
            statuses[key] = (status,[path,"public/arc-source.json","public/native-access.json"],reason)
    measured = {r["id"]:r["status"] for r in map(json.loads, assertions.read_text().splitlines())} if assertions.is_file() else {}
    for key in ids:
        if key not in measured:
            status, refs, reason = statuses.get(key, ("NOT_RUN",[], "existing_boundary_check_only" if existing_only
                                                      else "public_capture_did_not_complete"))
            append_status(run,key,status,refs,reason)
            measured[key] = status
    return STATUS_EXIT[aggregate_status(measured.values())]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("run", type=Path)
    parser.add_argument("--existing-only", action="store_true", help="Only read pre-existing official campaign evidence")
    parser.add_argument("--campaign", type=Path, help="An existing official Public25 campaign with a sealed ending build")
    args = parser.parse_args()
    raise SystemExit(main(args.config.resolve(), args.run.resolve(), existing_only=args.existing_only, campaign=args.campaign))
