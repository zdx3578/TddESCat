"""Attribute an edited generator across disjoint games using paid public menus."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from scripts.v14_public_prefix import public_blob, read_public_file, receipt_boundary
from scripts.v14_public_validation import checked_capture
from scripts.v19_discovery import checked_discovery_sources, checked_receipt_source
from scripts.v19_retrospective import run_discovery_julia
from scripts.v20_target_audit import require
from scripts.v21_cover_revisions import (checked_controls, checked_deletion, checked_proposal,
                                         replay_repetitions, replay_trials, revision_roots)
from scripts.v21_generator_ledger import check_publications, logical_ledger, read_state
from scripts.v21_support_preservation import checked_bindings, support_problems
from tests.bench.v14_computation_process import canonical, digest


def reopen(directory):
    verified = checked_capture(directory)
    summary = verified["summary"]
    require(summary["origin"]["status"] == "verified_bounded_launch", "Unverified original game")
    game, public = summary["game_id"], verified["public"]
    records = {}
    for receipt in verified["receipts"]:
        key = receipt["event"]
        event = json.loads(read_public_file(public, Path("events") / (key+".json"))[0])
        require(event["event_id"] == key and event["response_blob"] == receipt["response_sha256"]
                and key not in records, "Changed payment or receipt")
        records[key] = dict(event=event, response=public_blob(public, event["response_blob"]).decode())
    return dict(game=game, public=public, records=records, groups=verified["confirmed_origins"],
                identity=dict(game=game, build=summary["build"], receipts=summary["origin"]["receipt_chain_sha256"]))


def training_input(capture, row):
    records = capture["records"]
    require("receipt" in row and "role_cover" not in row["receipt"], "Hidden training dependency")

    def read(ref):
        return records[ref]["event"], json.loads(records[ref]["response"])

    ref = row["event"]
    event = records[ref]["event"]
    checked_receipt_source(row, event, read)
    checked_discovery_sources([row], set())
    return dict(game=capture["game"], before=records[event["before_ref"]], after=records[ref], family=row["family"])


def training_rows(capture, *, edits, history=False):
    public, groups = capture["public"], capture["groups"]

    def blob(ref):
        return public_blob(public, ref)

    def load(ref):
        return json.loads(blob(ref))

    pointer = json.loads(read_public_file(public, Path("learning/cognitive-current.json"))[0])
    last = load(pointer["manifest"])
    ref = last["self_diagnosis"]["record"]
    claim = audit = None
    if edits and not history:
        order = {}
        cursor = pointer["manifest"]
        while cursor is not None:
            require(cursor not in order, "Repeated epoch")
            order[cursor] = len(order)
            cursor = load(cursor)["parent"]
        ordinary = {k for k, v in capture["records"].items() if v["event"]["action"]["id"]}
        audit = check_publications(public, order, ordinary, groups, capture["game"], False)
        ledger, invalid, _ = read_state(last["graph"], blob)
        claims = [c for k, c in logical_ledger(ledger).items()
                  if k.startswith("claim/") and c["status"] == "comparison" and invalid.isdisjoint(c["reads"])]
        require(claims, "No committed, live comparison permission")
        claim = min(claims, key=lambda c: (c["sequence"], c["id"]))
        ref = claim["record"]
        checked_proposal(load(ref), groups)
    while ref:
        d = load(ref)
        raw = d.get("discovery") or {}
        if edits and raw:
            if history:
                raw["generator"] = dict(version=2)
            roots = revision_roots(d, groups)
            if len(roots) == 2:
                source = list(raw["sources"])
                for action in d["interventions"]:
                    source.extend(s["material"] for s in (action.get("discovery") or {}).get("sources", ()))
                index = {digest(r): r for r in source}
                materials = [index[r["id"]] for r in roots]
                break
        if not edits and raw.get("learning") == "generated":
            materials = raw["sources"]
            checked_discovery_sources(materials, set())
            require(len(materials) == 2, "Missing task method input")
            break
        require(claim is None, "Lost committed proof")
        ref = d["previous_record"]
    else:
        raise ValueError("No independent training pair")
    ancestry = [{groups.get(k) for k in [m["event"], *m["reads"]]} for m in materials]
    require(None not in set.union(*ancestry) and ancestry[0].isdisjoint(ancestry[1]), "Overlapping confirmations")
    return dict(inputs=[training_input(capture, m) for m in materials], rows=materials, ref=ref,
                identity=capture["identity"], groups=[sorted(s) for s in ancestry], claim=claim, audit=audit,
                published=None if claim is None else d["discovery"]["generator"]["proposal"])


def menu_problems(capture):
    # A question is scoped to one game's complete command and pre-menu.
    # Keep repeated rows for evidence and report their groups separately.
    cohorts, menus = defaultdict(list), defaultdict(list)
    prior = None
    gaps = defaultdict(int)
    for key, row in capture["records"].items():
        event, after = row["event"], json.loads(row["response"])
        cmd, before_ref = event["action"], event["before_ref"]
        before, prior = prior, after
        if not cmd["id"]:
            continue
        if cmd["id"] == 7 or receipt_boundary(event, before, after) != "continuous":
            gaps["boundary"] += 1
            continue
        other = tuple(sorted(a for a in before["available_actions"] if 1 <= a <= 6 and a != cmd["id"]))
        if not other:
            gaps["no_other_use"] += 1
            continue
        group, old = (capture["groups"].get(k) for k in (key, before_ref))
        if group is None or old is None:
            gaps["missing_group"] += 1
            continue
        strategy = dict(event=key, before=before_ref, group=group, prior_group=old, action=cmd,
                        menu=sorted(after["available_actions"]))
        cohorts[tuple(sorted(cmd.items())), other].append(strategy)
        menus[tuple(sorted(before["available_actions"]))].append(strategy)
    problems = [dict(game=capture["game"], use="command", command=dict(cmd), needs=[dict(action=dict(id=i)) for i in ids],
                     strategies=rows) for (cmd, ids), rows in sorted(cohorts.items())]
    # A separate preservation question asks whether any paid alternative
    # retained every entry of the original menu. The alternatives remain
    # distinct rows, even if their losses agree. It implies no shared policy.
    for ids, rows in sorted(menus.items()):
        if len({canonical(s["action"]) for s in rows}) >= 2:
            needs = [dict(action=dict(id=i)) for i in ids if 1 <= i <= 6]
            problems.append(dict(game=capture["game"], use="pre_menu", command=None, needs=needs, strategies=rows))
    return problems, dict(gaps)


def validate(edits, knowledge, problems, result):
    checked_bindings(problems, result.get("supports", ()))
    require(result["initial"] == result["regenerated"], "Reinduction changed the child")
    training = result["initial"]
    require(canonical(training["evidence"]) == canonical(edits["rows"]), "Changed public induction tasks")
    roots = [dict(id=digest(m), reader=dict(kind="all", threshold=1),
                  rows=[r["columns"] for r in m["proof"]["requirements"]]) for m in edits["rows"]]
    repeated = all(len({tuple(row) for row in r["rows"]}) == 1 for r in roots)
    trials = replay_repetitions(roots) if repeated else replay_trials(roots)
    require(canonical(trials) == canonical(training["trial"]), "Changed edit outcomes")
    rule = checked_deletion(trials["trials"], training["method"])
    if edits["published"]:
        require(rule == edits["published"]["child"]["body"]["rule"], "Unpublished regenerated rule")
    task = dict(version=1, programs=[dict(op="different", outer="all", inner="any")],
                sources=sorted(digest(m) for m in knowledge["rows"]))
    require(result["task_method"] == task, "Task knowledge is not from its assigned game")
    names = ("old_old", "new_knowledge", "new_generator", "both", "edit_removed")
    totals = {use: [dict(arm=name, verified=0, work=0, rows=0, rows_saved=0, calls_reduced=0,
                         selected_reductions=0, elapsed_ns=0, reduction_ns=0, restore_check_ns=0) for name in names]
              for use in dict.fromkeys(p["use"] for p in problems)}
    changes = []
    for problem, first, again in zip(problems, result["answers"], result["after"], strict=True):
        support = problem["use"] == "support"
        checked_controls(problem, first, rule, task, support=support)
        checked_controls(problem, again, rule, task, support=support)
        scores = [int(a["status"] == "verified") for a in first["arms"]]
        changes.append(dict(game=problem["game"], use=problem["use"], command=problem["command"],
                            events=[r["event"] for r in problem["strategies"]], scores=scores,
                            generator=scores[2]-scores[0], synergy=scores[3]-scores[1]-scores[2]+scores[0]))
        for index, arm in enumerate([*first["arms"], first["removed"]]):
            stats = totals[problem["use"]][index]
            stats["verified"] += 1
            stats["work"] += arm["work"]
            stats["elapsed_ns"] += arm["elapsed_ns"]
            for call in arm["execution"]["calls"]:
                n = len(call["answer"]["requirements"])
                saved = n-len(call.get("minima", call["answer"]["requirements"]))
                stats["rows"] += n
                stats["rows_saved"] += saved
                stats["calls_reduced"] += int(saved > 0)
                stats["selected_reductions"] += int(saved > 0 and call["answer"] == arm["solution"]["cover"])
                stats["reduction_ns"] += call.get("reduction_ns", 0)
                stats["restore_check_ns"] += call.get("restore_check_ns", 0)
    report = dict(problems=len(problems), strategies=sum(len(p["strategies"]) for p in problems),
                events=len({s["event"] for p in problems for s in p["strategies"]}),
                groups=len({s["group"] for p in problems for s in p.get("sources", p["strategies"])}),
                arms=totals, changes=changes, independently_new_solutions=sum(r["generator"] > 0 for r in changes),
                regressions=sum(r["generator"] < 0 for r in changes), synergy=sum(r["synergy"] for r in changes),
                claim="verified_equivalence_only")
    if "costs" in result:
        from scripts.v21_transfer_cost import checked_costs
        report["costs"] = checked_costs(result)
    return report


def transfer(revision, knowledge, targets, *, history=False, supports=False, costs=False):
    source = reopen(revision)
    learning = reopen(knowledge)
    edits = training_rows(source, edits=True, history=history)
    learned = training_rows(learning, edits=False)
    identities, problems, gaps = [source["identity"], learning["identity"]], [], {}
    additional, inputs, support_gaps = [], [], {}
    for directory in targets:
        target = reopen(directory)
        identities.append(target["identity"])
        items, rejected = menu_problems(target)
        problems.extend(items)
        gaps[target["game"]] = rejected
        if supports:
            bound, raw, support_gaps[target["game"]] = support_problems(target)
            additional.extend(bound)
            inputs.extend(raw)
    if supports:
        require(additional, "No readable support tasks")
    require(problems and all(len({x[k] for x in identities}) == len(identities) for k in ("game", "receipts")),
            "Empty target set, duplicate game or repeated launch")
    payload = dict(edits=edits.pop("inputs"), knowledge=learned.pop("inputs"), problems=problems+inputs, costs=costs)
    problems.extend(additional)
    result = run_discovery_julia("v21_revision_transfer.jl", payload)
    require(("costs" in result) == costs, "Missing or unrequested cost replay")
    report = validate(edits, learned, problems, result)
    return dict(scope="historical_reinduction" if history else "committed_comparison",
                launches=identities, edits=edits, knowledge=learned, gaps=gaps, problems=problems, result=result,
                report=report, support_gaps=support_gaps)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", type=Path, required=True)
    parser.add_argument("--knowledge", type=Path, required=True)
    parser.add_argument("--targets", type=Path, nargs="+", required=True)
    parser.add_argument("--history", action="store_true", help="Study original receipts without a publication claim")
    parser.add_argument("--supports", action="store_true", help="Check all original occurrences of shared shapes")
    parser.add_argument("--costs", action="store_true", help="Replay four balanced rotations including regeneration")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(not args.output.exists() and all(not args.output.resolve().is_relative_to(p.resolve())
            for p in (args.revision, args.knowledge, *args.targets)), "Use a new path outside all captures")
    data = transfer(args.revision, args.knowledge, args.targets, history=args.history, supports=args.supports,
                    costs=args.costs)
    with args.output.open("x") as f:
        json.dump(data, f, ensure_ascii=False)
    print(json.dumps({k: v for k, v in data["report"].items() if k != "changes"}, ensure_ascii=False))
