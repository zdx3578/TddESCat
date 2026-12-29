"""Rebuild phase repairs and their co-consumers from sealed live actions only.

A payment can cover several programs. Only a direct deletion in the phase
composition is attributed to a definition. Even a correct write absent from
the adjacent forecast is not evidence of a change to the chosen action.
"""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from scripts.check_v13_process import check_command_binding
from scripts.v14_effect_alternatives import confirmation_groups, record_confirmation_group
from scripts.v14_public_prefix import (check_event_names, checked_payment_index, checked_payment_seal,
                                       continuous_history, ordered_event_paths, public_blob, read_public_file)
from scripts.v21_common_actions import binding
from scripts.v21_effect_invention import InventionAudit, require, verify_service
from scripts.v21_effect_tasks import EffectAudit
from scripts.v21_effect_release import alternatives, unresolved
from scripts.v21_scoped_claims import final_programs, program_receipts, receipt_root
from scripts.v21_source_routes import phase_comparison
from scripts.v22_live_health import check_scorecard_open
from scripts.v22_operational import digest
from scripts.v22_phase_lineage import PhaseLineage
from scripts.v22_quotient_paths import verify as verify_quotients
from scripts.v22_receipts import observation
from scripts.v22_step_readings import boundary, layers
from tests.bench.v21_common_replay import edits, grade


def settled_uses(session, event, decision, check, prior, reply, receipt):
    """Re-derive this command's declared applications and the full settlement order."""
    paths = session.get("quotient_path_version", 0)
    require(type(paths) is int and paths in (0, 1)
            and type(decision.get("quotient_path_version", 0)) is int
            and decision.get("quotient_path_version", 0) == paths and decision["scoped_use_version"] in (5, 6)
            and decision["scoped_use_version"] == session.get("scoped_use_version", decision["scoped_use_version"]),
            "Changed live application protocol")
    require(decision["before_ref"] == event["before_ref"] and check["event_ref"] == event["event_id"]
            and digest(decision["action"]) == digest(event["action"]) == digest(check["action"]),
            "Crossed issued action")
    dispatch = decision["scoped_uses"]
    applications = final_programs(decision)
    require(digest(dispatch["applications"]) == digest(applications), "Substituted program consumer")
    settled = check["scoped_settlement"]
    outcomes = program_receipts(dispatch, decision, check, event, (prior, reply))
    require(settled["root"] == receipt_root(event) and digest(settled["applications"]) == digest(outcomes),
            "Unpaid or crossed program verdict")
    diagram = None
    if paths and decision.get("quotient_bindings"):
        diagram = verify_quotients(decision["quotient_bindings"], event, receipt)
        require(diagram["applications"] == sum(r["reader"] in ("member", "endpoint") for r in applications),
                "Lost quotient paths")
    return [dict(row, status=answer["status"]) for row, answer in zip(applications, outcomes, strict=True)], diagram


def phase_deletions(frame, parts, issued):
    """All single-provider deletions for this phase, without expanding providers x pixels."""
    owners = defaultdict(lambda: defaultdict(set))
    for p in parts:
        if not p["admission"] or p.get("release", {}).get("fit", {}).get("status") == "blocked":
            continue
        for x, y, _ in p["cells"]:
            owners[x, y][p["value"]].add(p["definition"])
        for x, y, value, _ in alternatives(p):
            owners[x, y][value].add(p["definition"])

    complete = set()
    lost, restored = defaultdict(list), defaultdict(list)
    for (x, y), claims in sorted(owners.items()):
        old = frame[y][x]
        if len(claims) == 1:
            (value, sources), = claims.items()
            write = (x, y, old, value)
            complete.add(write)
            if len(sources) == 1:
                lost[next(iter(sources))].append(write)
        else:
            # A disagreement becomes a write only if a single deletion
            # removes all but one value, including rival history readings.
            singles = Counter(next(iter(s)) for s in claims.values() if len(s) == 1)
            for key, n in singles.items():
                if n == len(claims)-1:
                    value, = [v for v, providers in claims.items() if providers != {key}]
                    restored[key].append((x, y, old, value))
    require(len(complete) == len(issued) and complete == set(map(tuple, issued)),
            "Phase composition differs from its admitted providers")
    return lost, restored


def endpoint_readers(decision, uses):
    """Keep aliases on the same binding. A replaced group never supplied the endpoint."""
    slots, suppliers = defaultdict(list), defaultdict(list)
    for use in uses:
        if use["reader"] in ("member", "endpoint"):
            slots[use["slot"]].append(use)
    groups = decision.get("quotient_bindings", [])
    require(set(slots) == set(range(1, len(groups)+1)), "Missing quotient payment")
    payments = []
    for k, group in enumerate(groups, 1):
        readers = slots[k]
        verdicts = {(r["reader"], r["role"], r["status"]) for r in readers}
        require(len(verdicts) == 1, "Inconsistent quotient aliases")
        kind, role, status = verdicts.pop()
        require(kind == group["kind"] and (role == "replaced") == (status == "not_issued"),
                "Borrowed quotient role")
        payments.append(dict(slot=k, kind=kind, role=role, status=status,
                             targets=digest(group["targets"]), applications=readers))
        if role != "replaced" and status in ("supported", "refuted"):
            for w in group["targets"]:
                if w[2] != w[3]:
                    suppliers[tuple(w)].append(k)
    return payments, suppliers


def experiment(public, event, decision, check):
    """Bind an actual phase question to its sealed prediction. Group removal is not per-program credit."""
    ticket = decision["effect_invention"]
    arb = decision["task_arbitration"]
    contracts = [c for c in decision["question_contracts"] if "effect_probe" in c]
    tested = ticket["participation"] in ("primary_experiment", "shared_experiment")
    require(len(contracts) == int(tested), "Different phase experiment")
    question = None
    if tested:
        contract, = contracts
        question = contract["question"]
        probe = contract["effect_probe"]
        before, command = event["before_ref"], event["command_ref"]
        raw = read_public_file(public, "predictions/"+command+".json")[0]
        require(sha256(raw).hexdigest() == event["dispatch"]["prediction_sha256"], "Changed question packet")
        issued = [p for p in arb["candidates"] if p["question"] == question and "effect_probe" in p]
        require(len(issued) == 1 and issued[0]["effect_probe"] == probe and question in arb["served"]
                and contract["before_ref"] == probe["before"] == before and probe["command"] == ticket["command"]
                and (arb["choice"]["question"] == question) == (ticket["participation"] == "primary_experiment"),
                "Foreign experiment or unserved question")
        status, reason = verify_service(decision, json.loads(raw), contract, check)
        settlement = check["question_settlement"]
        paid = [p for p in settlement["questions"] if p["question"] == question]
        require(len(paid) == 1 and paid[0]["event"] == settlement["event"] == event["event_id"]
                and paid[0]["before_ref"] == before and paid[0]["action"] == contract["action"] == event["action"]
                and paid[0]["attempted"] is True and (paid[0]["status"], paid[0]["reason"]) == (status, reason),
                "Unsettled phase experiment")
    # Compare the sealed, whole-source alternative only. Its counterfactual
    # command was not issued. It cannot validate a program or an outcome.
    contrast = None
    if decision.get("phase_route_version") == 1 and any("effect_probe" in p and p["ready"] for p in arb["candidates"]):
        require(arb.get("source_replay"), "Unsealed phase removal")
        contrast = phase_comparison(arb, None, None, arb["source_replay"], sealed=True)
        actual, other = contrast["actual"], contrast["trial"]
        require(actual["action"] == event["action"] and actual["question"] == arb["choice"]["question"]
                and contrast["removed"] == [k for k, p in enumerate(arb["candidates"], 1) if "effect_probe" in p]
                and (other is None or contrast["changed_command"] is (actual["action"] != other["action"])),
                "Foreign phase contrast")
    return dict(role=ticket["participation"], question=question, sealed_source_removal=contrast)


def frozen_layers(ticket, check, frame, final):
    """Reverse signed endpoint deltas independently of the public phase relation."""
    before = np.asarray(frame)
    truth = edits(before, np.asarray(final))
    outputs, _ = layers(ticket, before)
    forecast = ticket["forecast"]
    score, _ = grade(forecast["edits"], forecast["expects_empty"], before, truth)
    require(all(check[k] == v for k, v in score.items()), "Wrong final composition receipt")
    local, actual = outputs["local"], outputs["final"]
    added, removed = actual-local, local-actual
    return outputs, dict(truth=len(truth), final=len(actual), hits=len(truth & actual),
                         added=len(added), added_correct=len(added & truth),
                         removed=len(removed), removed_correct=len(removed & truth),
                         local_exact=bool(truth and local == truth), final_exact=bool(truth and actual == truth))


def application_row(decision, check, event, uses, prior, reply):
    """Compare deletions with the very same sealed endpoint and its paid consumers."""
    payments, suppliers = endpoint_readers(decision, uses)
    record = dict(quotients=payments, phase=[], proposals=Counter())
    ticket = decision["effect_invention"]
    menu = ticket["menu"]
    proposals = record["proposals"]
    proposals.update("excluded_" + x["reason"] for x in menu["excluded"])
    allowed = set(map(tuple, menu["commands"]))
    for call in menu["calls"]:
        proposals["calls"] += 1
        if call["proposed"]:
            proposals["offered"] += 1
            proposals["issued" if call["command"] == ticket["command"] else "unselected"] += 1
        elif not menu.get("experiment", True):
            proposals["disabled"] += 1
        elif tuple(call["command"]) not in allowed:
            proposals["outside_menu"] += 1
        elif any(r["conflicts"] for r in call["response"]["relations"]):
            proposals["conflicts"] += 1
        elif any(p["admission"] and unresolved(p) for p in call["response"]["trace"]["parts"]):
            proposals["unresolved"] += 1
        else:
            proposals["no_admitted_or_repair_targets"] += 1
    response = next((c["response"] for c in ticket["menu"]["calls"] if c["command"] == ticket["command"]), None)
    if response is None or not continuous_history(event, prior, reply):
        return record
    readers = {r["slot"]: r for r in uses if r["reader"] == "phase"}
    parts = response["trace"]["parts"]
    frame, frames = prior["frame"][-1], reply["frame"]
    issued = defaultdict(list)
    for p in parts:
        issued[p["phase"]["index"]].append(p)
    effects = {rel["phase"]["index"]: phase_deletions(frame, issued[rel["phase"]["index"]], rel["writes"])
               for rel in response["relations"]}
    adjacent = decision.get("adjacent_effect")
    outputs = {}
    if adjacent and check["adjacent_effect"]["status"] == "settled":
        require(adjacent["before"] == event["before_ref"] and adjacent["forecast"]["command"] == ticket["command"],
                "Foreign final forecast")
        outputs, record["composition"] = frozen_layers(adjacent, check["adjacent_effect"], frame, frames[-1])
    forecast = outputs.get("final", set())
    sites = {w[:2] for w in forecast}
    require(len(sites) == len(forecast) and suppliers.keys() <= forecast,
            "Paid quotient was absent from the issued endpoint")
    baseline = decision.get("action_effect_task")
    previous = defaultdict(set)
    if baseline:
        for rel in baseline["relations"]:
            i = rel["phase"]["index"]
            previous[len(frames)-1 if i is None else i].update(map(tuple, rel["writes"]))

    def measure(write, index):
        x, y, old, new = write
        require(0 <= y < len(frame) and 0 <= x < len(frame[y]) and frame[y][x] == old, "Wrong ablation input")
        actual = None
        if 0 <= index < len(frames) and y < len(frames[index]) and x < len(frames[index][y]):
            actual = frames[index][y][x]
        if actual is None:
            coverage = "unreadable"
        elif index != len(frames)-1:
            coverage = "intermediate"
        elif not outputs:
            coverage = "unknown"
        elif write in forecast:
            coverage = "covered"
        else:
            coverage = "different" if (x, y) in sites else "absent"
        endpoint = coverage in ("covered", "absent", "different")
        return dict(write=list(write), observed=actual, coverage=coverage,
                    layers=[name for name, rows in outputs.items() if write in rows] if endpoint else None,
                    existing_phase=(write in previous[index]) if baseline else None,
                    suppliers=suppliers.get(write, []) if coverage == "covered" else [])

    changes = check["effect_invention"]["generation"]["decisions"]
    for slot, use in readers.items():
        part = parts[slot-1]
        definition, idx = part["definition"], part["phase"]["index"]
        stage = changes[slot-1]["status"]
        position = len(frames)-1 if idx is None else idx
        lost, restored = effects[idx]
        receipt = check["effect_invention"]["parts"][slot-1]
        record["phase"].append(dict(use=use["id"], slot=slot, definition=definition, question=use["question"],
                                    binding=use["binding"], role=use["role"], phase=idx, index=position,
                                    admission=part["admission"], verdict=use["status"], decision=stage,
                                    wrong=receipt["wrong"], targets=len(part["cells"]),
                                    lost=[measure(w, position) for w in lost.get(definition, ())],
                                    restored=[measure(w, position) for w in restored.get(definition, ())]))
    return record


def join_reuses(actions, lineage):
    """Index only direct links. Deduplicate by paid use, then by physical endpoint."""
    by_root = {r["root"]: r for r in actions}
    require(len(by_root) == len(actions), "Duplicate payment root")
    readers = {}
    for row in actions:
        require(len({p["slot"] for p in row["phase"]}) == len(row["phase"]), "Repeated phase slot")
        for part in row["phase"]:
            key = part["use"]
            require(key not in readers, "Reused consumer id")
            readers[key] = (row, part)

    def paid(origin, definition, stage):
        require(origin["use"] in readers, "Unpaid phase lineage")
        row, part = readers[origin["use"]]
        require(all(row[k] == origin[k] for k in ("sequence", "event", "before", "root"))
                and part["definition"] == definition and part["decision"] == stage
                and part["verdict"] == origin["status"] and part["role"] == origin["role"]
                and part["binding"] == origin["binding"] and part["admission"] == origin["admission"],
                "Different phase consumer or payment")
        return row, part

    reused, versions = set(), set()
    for link in lineage["links"]:
        parent, child, failure = link["parent"], link["child"], link["failure"]
        owner, failed = paid(failure, parent["definition"], "refuted")
        revision = failure["use"], child["definition"]
        require(revision not in versions and failure["wrong"] and failure["wrong"] == failed["wrong"]
                and set(parent["ports"]) < set(child["ports"]) and link["witnesses"],
                "Duplicate repair or missing counterexample")
        versions.add(revision)
        for witness in link["witnesses"]:
            i, x, y = witness["counterexample"]
            j, _, _ = witness["earlier"]
            require(1 <= i <= len(child["sources"]) and 1 <= j <= len(child["sources"])
                    and child["sources"][i-1] == dict(before=failure["before"], event=failure["event"])
                    and [x, y] in failed["wrong"] and child["sources"][j-1] in parent["sources"]
                    and witness["removed"] in set(child["ports"])-set(parent["ports"]),
                    "Unrelated phase counterexample")
        for birth in (parent, child):
            source = by_root.get(birth["root"])
            require(source and (source["attempt"], source["segment"]) == (owner["attempt"], owner["segment"])
                    and all(source[k] == birth[k] for k in ("sequence", "event", "before"))
                    and birth["definition"] in source["generated"], "Unbound generated phase")
        require(parent["sequence"] < failure["sequence"] <= child["sequence"], "Crossed phase versions")
        grant = link.get("validation")
        if grant:
            authorized, _ = paid(grant, child["definition"], "admitted")
            proof = grant["grant"]
            require(child["sequence"] < grant["sequence"] and authorized["segment"] == owner["segment"]
                    and authorized["attempt"] == owner["attempt"] and grant["status"] == "supported"
                    and all(proof[k] == authorized[k] for k in ("before", "event", "group"))
                    and proof["definition"] == child["definition"] and proof["group"] not in proof["source_groups"],
                    "Self-authorized phase")
        require(len({u["use"] for u in link["reuses"]}) == len(link["reuses"]), "Repeated use on a repair link")
        for reuse in link["reuses"]:
            row, part = paid(reuse, child["definition"], "used")
            require(grant and grant["sequence"] < row["sequence"] and part["admission"] == grant["grant"]["id"]
                    and row["segment"] == owner["segment"] and row["prefix"] != authorized["prefix"]
                    and row["attempt"] == owner["attempt"] and reuse["status"] == "supported"
                    and part["phase"] == reuse["phase"] and row["group"] == reuse["group"]
                    and [x["write"] for x in part["lost"]] == reuse["unique_phase_writes"],
                    "Changed authorization, phase or deletion")
            independent = (row["group"] is not None and row["group"] != proof["group"]
                           and row["group"] not in proof["source_groups"]
                           and row["before"] not in (proof["event"], proof["before"])
                           and all(row["before"] not in s.values() for s in child["sources"]))
            require(reuse["independent"] is independent, "Unaudited independent use")
            if independent and reuse["emitted"]:
                reused.add(reuse["use"])
    counts = ablation_counts(actions, reused)
    require(counts["events"] == lineage["independent_events"] and
            counts["lost"] == lineage["unique_phase_writes"], "Different repair denominator")
    return counts


def ablation_counts(actions, only=None):
    """Separate provider deletions, event/frame/sites and the signed whole-endpoint delta."""
    counts = Counter(events=0, applications=0, lost=0, restored=0, positions=0, endpoint_positions=0,
                     local_to_final_added=0, local_to_final_removed=0, supported_quotient=0)
    for row in actions:
        paid = [p for p in row["phase"] if p["admission"] and (only is None or p["use"] in only)]
        if not paid:
            continue
        counts.update(events=1, applications=len(paid))
        if "composition" in row:
            whole = row["composition"]
            for key in ("added", "added_correct", "removed", "removed_correct"):
                counts["whole_" + key] += whole[key]
            counts["whole_improved"] += int(whole["final_exact"] and not whole["local_exact"])
            counts["whole_regressed"] += int(whole["local_exact"] and not whole["final_exact"])
        seen, exposed = {}, set()
        for part in paid:
            counts.update(lost=len(part["lost"]), restored=len(part["restored"]))
            for item in part["restored"]:
                exposed.add((part["index"], *item["write"][:2]))
            for item in part["lost"]:
                key = (part["index"], *item["write"][:2])
                seen.setdefault(key, {})[tuple(item["write"])] = item
        counts.update(positions=len(seen), restored_positions=len(exposed))
        for assignments in seen.values():
            if len(assignments) > 1:
                counts["inconsistent_projections"] += 1
                continue
            (write, item), = assignments.items()
            correct = item["observed"] == write[3]
            counts[item["coverage"]] += 1
            if item["observed"] is not None:
                counts["correct" if correct else "incorrect"] += 1
            counts["prior_phase"] += int(item["existing_phase"] is True)
            if item["suppliers"]:
                require(item["coverage"] == "covered", "Unbound quotient coverage")
                statuses = {row["quotients"][k-1]["status"] for k in item["suppliers"]}
                if row["diagram"] is None:
                    counts["unverified_quotient_paths"] += 1
                else:
                    counts["supported_quotient" if "supported" in statuses else "refuted_quotient_only"] += 1
            layers_seen = item["layers"]
            if layers_seen is None:
                continue
            counts["endpoint_positions"] += 1
            require(("final" in layers_seen) == (item["coverage"] == "covered"), "Wrong final comparison")
            for layer in layers_seen:
                counts["in_" + layer] += 1
            if ("local" in layers_seen) != ("final" in layers_seen):
                key = "local_to_final_added" if "final" in layers_seen else "local_to_final_removed"
                counts[key] += 1
                counts[key+"_correct"] += int(correct)
            contrast = row["experiment"]["sealed_source_removal"]
            if not contrast or not contrast["trial"]:
                counts["no_source_contrast"] += 1
            elif contrast["changed_command"]:
                counts["unobserved_alternate_command"] += 1
            else:
                counts["no_phase_free_endpoint"] += 1
    return dict(counts)


def review(public, game, steps, last_prefix, *, methods=None):
    """Open every original dispatch and receipt. No externally supplied lineage is accepted."""
    session = json.loads(read_public_file(public, "learning/session.json")[0])
    version = session.get("scoped_use_version", 0)
    branches = session.get("phase_branch_version", 0)
    require(type(version) is int and 0 <= version <= 5 and type(branches) is int and 0 <= branches <= 2,
            "Unknown phase consumer protocol")
    if version < 5 or not branches or session["frozen"]:
        return dict(game=game, status="unavailable", causal_authority=False, counts={},
                    protocol=dict(scoped_use=version, phase=branches, frozen=session["frozen"]))
    require(session.get("paid_check_version") == 1 and session.get("confirmation_source_version") == 2,
            "No signed payment or original group")
    audit = InventionAudit(compare_reads=methods is not None)
    lineage, baseline = PhaseLineage(), EffectAudit()
    segment = 0
    groups = confirmation_groups(session)
    issued, observed, actions = set(), set(), []
    prefix, previous = digest([game]), None
    totals = Counter()

    @lru_cache(maxsize=12)
    def receipt(ref):
        require(ref in observed, "Foreign or future receipt")
        event = json.loads(read_public_file(public, "events/"+ref+".json")[0])
        require(event["event_id"] == ref, "Different receipt")
        return event, json.loads(public_blob(public, event["response_blob"]))

    for path in ordered_event_paths(public):
        require(path.stem not in observed, "Repeated event")
        observed.add(path.stem)
        event, reply = receipt(path.stem)
        check_event_names(event)
        if previous is None and event["sequence"] == 2:
            check_scorecard_open(public, event, game)
        require(type(event["sequence"]) is int and (previous or event["sequence"] in (1, 2))
                and event["before_ref"] == (previous[0]["event_id"] if previous else None) and
                (not previous or event["sequence"] == previous[0]["sequence"]+1) and reply["game_id"] == game,
                "Discontinuous program input")
        check_command_binding(public, event, game, previous=previous)
        action = binding(event["action"])
        origin = prefix
        prefix = digest([prefix, action, observation(reply)])
        if not action[0]:
            segment += 1
            baseline.reset()
            audit.reset()
            lineage.reset()
            previous = event, reply
            continue
        cmd, ref = event["command_ref"], event["event_id"]
        require(previous and cmd not in issued and len(actions) < len(steps), "Duplicate or extra dispatch")
        issued.add(cmd)
        step = steps[len(actions)]
        raw, _ = read_public_file(public, "decisions/"+cmd+".json")
        sealed = sha256(raw).hexdigest()
        decision = json.loads(raw)
        meta = dict(step=len(actions)+1, command=cmd, prefix=origin, decision=sealed, event=ref,
                    before=event["before_ref"], action=action, segment=segment,
                    boundary=boundary(event, previous[1], reply, decision.get("adjacent_effect")))
        require(digest(meta) == digest({k: step[k] for k in meta}), "Different pre-action prefix at "+cmd)
        raw, _ = read_public_file(public, "checks/"+cmd+".json")
        paid = sha256(raw).hexdigest()
        checked_payment_seal(public, session, decision, event, sealed, paid)
        check = json.loads(raw)
        del raw
        record_confirmation_group(groups, event, decision, check, receipt)
        baseline.verify(session, decision, check, event, previous, reply)
        audit.verify(session, decision, check, event, previous, reply, confirmed_groups=groups, lineage=lineage)
        prior = previous[1]
        uses, diagram = settled_uses(session, event, decision, check, prior, reply, receipt)
        ticket, result = decision["effect_invention"], check["effect_invention"]
        lineage.record(event, ticket, result, uses, groups[ref], prior, reply)
        row = application_row(decision, check, event, uses, prior, reply)
        experiment_row = experiment(public, event, decision, check)
        actions.append(dict(**meta, **row, root=receipt_root(event), sequence=event["sequence"], payment=paid,
                            response=event["response_blob"], attempt=event["intervention_group"],
                            experiment=experiment_row, diagram=diagram,
                            group=groups[ref], generated=[a["definition"] for a in result["generation"]["accepted"]]))
        totals.update({"menu_" + k: v for k, v in row["proposals"].items()})
        totals.update("phase_" + p["verdict"] for p in row["phase"])
        totals.update("quotient_" + q["status"] for q in row["quotients"])
        totals.update(actions=1, programs=len(uses), quotients=len(row["quotients"]), phase=len(row["phase"]),
                      joint_actions=int(bool(row["phase"] and row["quotients"])))
        if meta["boundary"] != "continuous":
            segment += 1
        previous = event, reply
    require(len(actions) == len(steps) > 0 and prefix == last_prefix, "Incomplete or foreign prefix")
    checked_payment_index(public, session, issued)
    if methods is not None and audit.reader is not None:
        from scripts.v22_read_health import measured_methods
        methods.update(measured_methods(audit)[0])
    report = lineage.report()
    independent = join_reuses(actions, report)
    require(totals["phase"] == report.get("paid", 0), "Missing paid phase reader")
    totals.update(repairs=len(report["repairs"]), refuted=report.get("refuted", 0),
                  phase_open=totals["phase"]-totals["phase_supported"]-totals["phase_refuted"],
                  repaired_events=report["refuted_events_with_repair"], reused_events=report["reissued_events"])
    return dict(game=game, status="verified", causal_authority=False, counts=dict(totals), last_prefix=prefix,
                phase_prediction_gain=None, control_gain=None,
                observed_paths=bool(session.get("quotient_path_version")),
                sealed_routes=session.get("phase_route_version") == 1, actions=actions, lineage=report,
                independent=independent, deletions=ablation_counts(actions))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("receipts", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    summary = json.loads((args.receipts/"summary.json").read_bytes())
    rows = json.loads((args.receipts/"steps.json").read_bytes())
    require(summary["partial"] is False and summary["actions"] == len(rows), "Incomplete reference run")
    report = review(args.public, summary["game"], rows, summary["last_prefix"])
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    print(json.dumps({k: v for k, v in report.items() if k not in ("actions", "lineage")}, sort_keys=True))
