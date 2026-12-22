"""Recompute a role replacement and distinct authority cuts from a sealed, unpaid ticket."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, require
from scripts.v14_effect_alternatives import confirmation_groups, record_confirmation_group
from scripts.v14_public_prefix import public_blob, read_public_decision
from scripts.v18_numeric_dispatch import DispatchGraph
from scripts.v19_spatial_replication import spatial_replication
from scripts.v21_control_paths import spatial_replication_basis
from scripts.v21_metered_motion import description, reading, transition
from scripts.v21_motion_settlements import activation
from scripts.v21_scoped_claims import digest
from tests.bench import measurement_audit as meter
from tests.bench.v14_computation_process import digest as control_digest
from tests.bench.v14_numeric_process import components, shape
from tests.bench.v21_domain_matrix import confirmed


def project(raw, target):
    """Rebuild the debit and object writes separately, in public x/y coordinates."""
    motion, role = target["meter_motion"], target["role"]
    binding, face, box = description(motion)
    start, end = target["binding"]["point"], target["destination"]
    frame = [line.copy() for line in raw["frame"][-1]]
    data = transition(role, start, end, motion, raw, raw)
    require(data and not data["complete"], "An unchanged frame cannot settle this motion")
    floor, = {frame[end[1]+j][end[0]+i] for i, j, _ in role}
    for i, j, ink in role:
        frame[start[1]+j][start[0]+i] = floor
        frame[end[1]+j][end[0]+i] = ink
    bars = meter.stripes(box)
    for n, cells in enumerate(reversed(bars) if binding["from_end"] else bars):
        for x, y in cells:
            frame[y][x] = face["fill"] if n < data["expected"] else binding["blank"]
    require(reading(frame, motion) == data["expected"]
            and transition(role, start, end, motion, raw, dict(raw, frame=[frame]))["complete"],
            "The displayed motion is not fully determined")
    key = sha256(bytes(value for column in zip(*frame, strict=True) for value in column)).hexdigest()
    return dict(input=data["input"], expected=data["expected"], frame=key)


def check_motion(report, decision, receipts, checks, groups):
    contract, = [c for c in decision["question_contracts"] if (c.get("control_use") or {}).get("return_receipt")]
    use = contract["control_use"]
    d, grant = use["definition"], use["grant"]
    basis = spatial_replication_basis(use, receipts.__getitem__)
    ref = decision["before_ref"]
    event, final = receipts[ref]
    previous = event["before_ref"]
    original, origin = receipts[previous]
    request = checks[previous]["scoped_settlement"]["motion_request"]
    payment = checks[ref]["scoped_settlement"]["motion_payment"]
    answer, = [a for a in checks[previous]["control_qualifications"] if a["question"] == request["reader"]]
    outcome = {k: answer[k] for k in ("event", "scope", "question", "result", "ports", "status", "group",
                                      "source_outside", "replication_proof", "proof_paths")}
    sources = {s for path in outcome["proof_paths"] for s in path["sources"]}
    grant_material = dict(scope=use["scope"], event=previous, before=original["before_ref"],
                          sequence=original["sequence"], group=groups[previous], response=original["response_blob"],
                          proof=control_digest(outcome))
    root = checks[previous]["scoped_settlement"]["root"]
    post = checks[ref]["scoped_settlement"]["root"]
    reader = request["reader"]
    scope = digest(["motion-return", grant["id"]])
    claim = "scoped-fact/" + digest([previous, digest([root, scope, reader])])
    resolution = "scoped-fact/" + digest([ref, digest([post, claim, scope])])
    require(answer["admitted"] == grant == dict(grant_material, id=control_digest(grant_material))
            and outcome["source_outside"] is True and outcome["status"] == "supported"
            and outcome["event"] == previous and outcome["scope"] == use["scope"] and not answer["scope_conflict"]
            and outcome["proof_paths"] and all(path["mode"] == "replication" for path in outcome["proof_paths"])
            and grant["proof"] == answer["evidence_ref"] and groups[previous]
            and request["sources"] == sorted(sources | {previous}) and groups[previous] not in {groups.get(s) for s in sources}
            and request["id"] == claim == payment["request"] and payment["id"] == resolution,
            "The evidence for the control or its specific successor changed")
    paid = activation(dict(motion_experiment={"version": decision["motion_experiment_version"]},
                           motion_payment=payment, grant=grant, withdrawn=False))
    require(ref == use["before_ref"] == contract["before_ref"] and contract["question"] == report["question"]
            and use["question"] == contract["question"] == decision["task_arbitration"]["choice"]["question"]
            and use["participation"] == "dispatch" and grant["scope"] == use["scope"] == control_digest(d) == report["scope"]
            and grant["event"] == previous and grant["response"] == original["response_blob"]
            and d["action"] == original["action"] == decision["action"]
            and use["return_receipt"] == report["paid"] == paid and paid["request"] == request["id"]
            and request["authority"] == use["scope"] and request["event"] == previous and paid["event"] == ref
            and request["grant"] == grant["id"] and request["scope"] == paid["scope"]
            and groups[ref] and groups[ref] not in {groups.get(s) for s in request["sources"] + [previous]}
            and basis and basis == use["replication_basis"]
            and spatial_replication(dict(use, training=basis), receipts.__getitem__) == use["replication"],
            "The grant, prior proof or return receipt is detached")
    t = d["target"]
    leg = transition(t["role"], t["destination"], t["binding"]["point"], t["meter_motion"], origin, final)
    require(leg and leg["complete"] and leg == payment["measurement"]
            and event["action"] == request["intent"]["reverse"], "The observed reverse leg differs")
    prediction = project(final, t)
    for key, permit, valid, returned, output in (
            ("baseline", True, True, True, prediction), ("control", False, False, False, prediction),
            ("payment", False, True, False, prediction), ("common", False, False, False, None)):
        expected = dict(permit=permit, prediction=output, grant=valid, payment=returned)
        require(digest(report[key]) == digest(expected), "Unexpected effect of withdrawal " + key)
    return prediction


def read_roles(graph, run):
    state = graph.named(run["state"])
    relations = graph.struct(state["relations"], "RelationAgenda", 32)
    memory = graph.struct(relations[0], "TransitionMemory", 28)
    registry = graph.mapping(graph.struct(state["knowledge"], "OnlineKnowledge", 25)[20])
    catalog = graph.mapping(memory[16])
    jobs = [graph.named(ref) for ref in graph.vector(memory[17])]
    roles = {}
    for name, atom in catalog.items():
        if not name.startswith("definition-role/"):
            continue
        role = graph.value(atom)
        require(role == graph.value(registry[name]), "Readers saw different role languages")
        paths = role.get("occurrences", [role])
        if len(paths) > 1:
            roles[name] = paths
    return roles, jobs


def check_role(case, paths, groups, receipts):
    name = case["name"]
    first, other = case["original"], case["replacement"]
    cut, expired = case["withdrawn"], set(case["expired"])
    pre, post = case["pair"]
    source, output = receipts[post]
    trigger, phase = case["scope"]
    require(case["paths"] == paths and paths[0] == first and cut in first["reads"]
            and {pre, post}.isdisjoint(expired | {cut}) and expired and case["restored"] is True
            and case["late"] is False and all(not set(r["reads"]).isdisjoint(expired | {cut}) for r in paths)
            and next(r for r in paths if cut not in r["reads"]) == other
            and source["before_ref"] == pre and source["action"]["id"] == trigger[1]
            and trigger[0] == receipts[pre][1]["levels_completed"] and 0 <= phase <= len(output["frame"]),
            "Substitution changed the reader, the withdrawal or the archived paths")
    support = []
    for role in (first, other):
        template = tuple(sorted(map(tuple, role["template"])))
        at = role["observed_at"]
        before = receipts[at][0]["before_ref"]
        require(name == "definition-role/" + role["parent"] + "/" + digest([role["port"], role["template"]])
                and {before, at} <= set(role["reads"])
                and template in {shape(ink, cells) for ink, cells in components(receipts[before][1]["frame"][-1])},
                "Missing source object or mismatched role")
        support.append({groups.get(ref) for ref in role["reads"]})
    require(support[0].isdisjoint(support[1]) and None not in set.union(*support),
            "Repeated confirmations are not independent evidence")
    before = receipts[pre][1]["frame"][-1]
    after = output["frame"][phase-1]
    cells = [point for ink, obj in components(before) if shape(ink, obj) == template for point in obj]
    require(any(before[y][x] != after[y][x] for x, y in cells)
            and sorted([x, y, after[y][x]] for x, y in cells) == case["pixels"]
            and dict(case["frozen"])[name] == digest(first) and dict(case["rebound"])[name] == digest(other),
            "The rebound role did not read the recorded public pixels")
    return [sorted(values) for values in support]


def frozen_inputs(public, result):
    head = json.loads((public / "learning/cognitive-current.json").read_bytes())["manifest"]
    epoch = json.loads(public_blob(public, head))
    before = epoch["event"]
    require(head == result["head"] and before == result["before"] and result["dispatches"] == 0
            and epoch["changes"]["phase"] == "dispatch", "Not the original pre-command epoch")
    game = json.loads((public / "arc-source.json").read_bytes())["game_id"]
    groups = confirmation_groups(json.loads((public / "learning/session.json").read_bytes()))
    receipts, checks = {}, {}
    previous = None
    for _, _, event, _, raw, decision, check in confirmed(public, epoch["sequence"]):
        check_command_binding(public, event, game, previous=previous)
        ref = event["event_id"]
        previous = receipts[ref] = event, raw
        if check:
            record_confirmation_group(groups, event, decision, check, receipts.__getitem__)
            if "scoped_settlement" in check and event["sequence"] >= epoch["sequence"] - 1:
                checks[ref] = {k: check[k] for k in ("control_qualifications", "scoped_settlement")}
    name = f'c{epoch["sequence"]+1:09d}.json'
    require(previous and previous[0]["event_id"] == before and previous[0]["response_blob"] == epoch["response"]
            and not (public / "commands" / name).exists() and not (public / "checks" / name).exists()
            and not any((public / "events").glob("*-" + name))
            and sha256((public / "decisions" / name).read_bytes()).hexdigest() == result["seal"],
            "The interrupted ticket was replaced or has already been issued")
    decision = read_public_decision(public, name)
    require(decision["before_ref"] == before and decision["command_id"] + ".json" == name,
            "Wrong debit boundary")
    graph = DispatchGraph(epoch["graph"], lambda ref: public_blob(public, ref))
    graph.forecasts(decision, result["seal"])
    run = graph.named(graph.named(graph.root)["run"])
    roles, jobs = read_roles(graph, run)
    return decision, receipts, checks, groups, roles, jobs, graph


def audit(public, result):
    decision, receipts, checks, groups, roles, jobs, graph = frozen_inputs(public, result)
    counts = result["roles"]
    distinct = {k: ps for k, ps in roles.items() if len({tuple(p["reads"]) for p in ps}) > 1}
    disjoint = set()
    for key, paths in distinct.items():
        roots = [{groups.get(e) for e in p["reads"]} for p in paths]
        if None not in roots[0] and any(None not in g and roots[0].isdisjoint(g) for g in roots[1:]):
            disjoint.add(key)
    cases = counts["cases"]
    require(counts["multiple"] == len(roles) and counts["distinct"] == len(distinct)
            and counts["disjoint"] == len(disjoint) and cases
            and len({c["name"] for c in cases}) == len(cases), "Changed population of independent proofs")
    evidence = []
    for case in cases:
        key = case["name"]
        require(key in disjoint and any(graph.value(job["source"]) == case["pair"][1]
                and graph.value(job["scope"]) == case["scope"] and graph.value(job["reads"]) == case["frozen"]
                and graph.value(graph.mapping(job["bindings"])[key]) == case["original"] for job in jobs),
                "The reader was not pending on this checkpoint")
        evidence.append(check_role(case, roles[key], groups, receipts))
    prediction = check_motion(result["motion"], decision, receipts, checks, groups)
    return dict(head=result["head"], paid=len(groups), ordinary_groups=len(set(groups.values())-{None}),
                alternatives=len(distinct), separate=len(disjoint), read_groups=evidence,
                prediction=prediction, issued=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.public, json.loads(args.report.read_bytes())), sort_keys=True))
