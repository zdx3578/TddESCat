"""Reconstruct rejected first instructions and replay only dispatched public readers."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root / "python/src"), str(root)]

from scripts.check_v13_process import check_command_binding
from scripts.v14_public_prefix import (
    check_event_names, expand_effect_question_lists, ordered_event_paths, public_blob, read_public_check, receipt_boundary,
)
from scripts.v20_target_audit import context, load, require
from tests.bench.v14_computation_process import digest as wire_hash
from tests.bench.v14_numeric_process import components, digest, integer_program, read_state, scoped_read


def check_protocol(session, decision=None, raw=False, *, configured=None):
    # Missing versions are legal only for offline reading of the old protocol.
    key = "unified_cognition_version"
    current = session.get(key)
    if key in session or configured is not None:
        require(type(current) is int and current == 1 and
                (configured is None or type(configured) is int and configured == current),
                "Invalid session cognition version")
    if decision is None:
        return
    expected = current == 1 and not raw and (not session.get("frozen") or session.get("frozen_relation_version") == 1)
    require((key in decision) == (key in session) and type(decision.get(key)) is type(current)
            and decision.get(key) == current and ("query_batch" in decision) == expected,
            "Cognition version or required blocked-query evidence changed")
    if expected:
        require(decision["query_batch"]["transfer"] is (session.get("frozen_relation_version") == 1),
                "Changed target-local query scope")


def historical(data):
    """The old file has no per-expression branch evidence. Do not impute it."""
    sequences = defaultdict(list)
    refusals, requests, variants = Counter(), Counter(), Counter()
    seen = set()
    for row in data["checks"]:
        command = tuple(row[k] for k in ("id", "x", "y") if k in row)
        require(row["id"] != 6 or len(command) == 3, "Incomplete historical click")
        key = command, tuple(row["sought"])
        step = row["step"]
        require((key, step) not in seen and row["policy"] and len(set(row["policy"])) == len(row["policy"]),
                "Duplicated historical request")
        seen.add((key, step))
        reason = row["rejected"]
        primary = row["primary"]
        if primary is None:
            require(reason == "missing_target_producer", "No historical binding for refusal")
        else:
            require(primary["step"] == step and primary["id"] == command[0]
                    and primary["reason"] == reason == "competing_measurement_successors"
                    and primary["truth"] == "unknown_truth" and primary["status"] == "unverified"
                    and primary["support"] and all(i < step for i in primary["support"]),
                    "Unconfirmed or future historical producer")
            meters = [f for f in primary["fragments"] if f["family"] == "measurement"]
            motion = [f["expected"] for f in primary["fragments"] if f["family"] == "translation"]
            require(len(meters) == 1 and meters[0]["expected"] == "nothing" and len(motion) == 2
                    and motion[0] == motion[1], "Historical joint refusal lost a required port")
            variants[row["count_variants"]] += 1
        requests[reason] += len(row["policy"])
        refusals[reason] += 1
        sequences[key].append(row)
    require(requests == data["strategies"]["first_rejection"] and
            refusals == data["unique_task_and_action"]["first_rejection"], "Historical denominators changed")
    changes = []
    for (command, sought), rows in sorted(sequences.items()):
        rows.sort(key=lambda r: r["step"])
        require(all(r["policy"] == rows[0]["policy"] for r in rows), "Lost a waiting strategy")
        bound = [r for r in rows if r["primary"]]
        changes.append(dict(command=command, sought=sought, policies=rows[0]["policy"],
                            missing=[r["step"] for r in rows if r["primary"] is None],
                            first_bound=bound[0]["step"] if bound else None,
                            still_unresolved=[r["step"] for r in bound],
                            supports=[r["primary"]["support"] for r in bound],
                            variants=[r["count_variants"] for r in bound]))
    return dict(requests=sum(requests.values()), attempts=sum(refusals.values()), refusals=refusals,
                variants=variants, changes=changes, expression_branches="unavailable", interventions=0)


def continuous(event, prior, response):
    frame = prior["frame"][-1]
    return (receipt_boundary(event, prior, response) == "continuous" and event["action"]["id"] != 7
            and response["state"] == "NOT_FINISHED" and all(
                len(f) == len(frame) and all(len(r) == len(frame[0]) for r in f) for f in response["frame"]))


def read_probe(probe, event, prior, response):
    if not continuous(event, prior, response):
        return dict(status="interrupted", value=None, excluded=[])
    before, after = prior["frame"][-1], response["frame"][-1]
    if probe["kind"] == "support":
        def visible(frame, support):
            require(support and all(0 <= y < len(frame) and 0 <= x < len(frame[y]) for x, y, _ in support),
                    "Support probe outside its visible domain")
            return all(frame[y][x] == color for x, y, color in support)

        source, target = probe["source"], probe["target"]
        require(visible(before, source) and not visible(before, target) and len(source) == len(target)
                and len({(a-x, b-y, c-z) for (x, y, z), (a, b, c) in zip(source, target)}) == 1
                and all(a[2] == b[2] for a, b in zip(source, target)), "No observable support contrast")
        original, moved = visible(after, source), visible(after, target)
        excluded = ([] if original and not moved else ["persistence"]) + (
            [] if moved and not original else ["displacement"])
        return dict(status="separated" if original != moved else "neither",
                    value=dict(original=original, moved=moved), excluded=excluded)
    require(probe["kind"] == "value", "Unknown quantity experiment")
    scope = probe["binding"]
    alternatives = probe["alternatives"]
    require(len({a["value"] for a in alternatives}) >= 2, "Indistinguishable quantity branches")
    initial = scoped_read(scope, before, components(before))[0]
    actual = scoped_read(scope, after, components(after))[0] if initial == scope["before"] else None
    if actual is None:
        return dict(status="unread", value=None, excluded=[])
    excluded = sorted({p["definition"] for p in alternatives if p["value"] != actual})
    return dict(status="separated" if any(p["value"] == actual for p in alternatives) else "neither",
                value=actual, excluded=excluded)


def verify_quantity(effect, frame, groups, command, previous):
    scope, binding = effect["contract"], effect["binding"]
    require(scope["family"] == effect["family"] and all(
        scope[k] == binding[k] for k in ("instance", "before", "capacity", "unit")), "Changed quantity role")
    x, state = read_state(scope, frame, groups, command, previous)
    values, seen, gaps = set(), False, set()
    for branch in effect["branches"]:
        expr = branch["expression"]
        atoms = [state["features"].get(k) == v if k in state["features"] else None for k, v in expr["guard"]]
        truth = "disproven" if False in atoms else "unknown_truth" if None in atoms else "proven"
        raw = integer_program(int(expr["code"]), iter(expr["ports"]), x, state["slots"])
        valid = raw is not None and raw >= 0 and (scope["capacity"] is None or raw <= scope["capacity"])
        status = "read" if valid else "missing_operand" if raw is None else "outside_domain"
        require(branch["definition"] == digest([scope["instance"], expr]) and branch["applicable"] == truth
                and branch["status"] == status and branch["raw"] == raw and branch["value"] == (raw if valid else None),
                "Quantity expression, guard or codomain disagrees with the public input")
        if status != "read":
            gaps.add(status)
        if truth == "disproven":
            continue
        seen = True
        if truth != "proven":
            gaps.add("unknown_guard")
        if not valid:
            gaps.add("missing_value")
        elif truth == "proven":
            values.add(raw)
    complete = seen and not ({"unknown_guard", "missing_value"} & gaps)
    if not seen:
        gaps.add("no_expression")
    if len(values) > 1:
        gaps.add("value_conflict")
    require(set(effect["gaps"]) == gaps and effect["complete"] is complete and
            effect["known_bounds"] == ([min(values), max(values)] if values else None) and
            effect["expected"] == (next(iter(values)) if complete and len(values) == 1 else None),
            "Ambiguous quantity was promoted to an exact value")


def outcome_status(observations, acquired):
    if any(o["status"] == "separated" for o in observations):
        return "separated"
    if any(o["status"] == "neither" for o in observations):
        return "neither"
    return "producer_observed" if not observations and acquired else "unresolved"


def request_outcome(row, action, observations, producer):
    binding, = (b for b in row["bindings"] if b["action"] == action)
    local = [o for o in observations if o["id"] in binding["readers"]]
    sought = row["request"].get("layout", {}).get("relations")
    acquired = producer and any(not sought or p["relations"] == sought for p in [producer, *producer["domains"]])
    return dict(id=row["id"], readers=binding["readers"], status=outcome_status(local, acquired))


def matches_effect(probe, effect):
    binding = effect["binding"]
    if not binding:
        return False
    if probe["kind"] == "support" and effect["family"] == "translation" and effect["expected"]:
        dx, dy = effect["expected"]
        return (probe["source"] == binding["support"] and probe["target"] ==
                [[x + dx, y + dy, c] for x, y, c in binding["support"]])
    if probe["kind"] == "value" and "contract" in effect:
        scope = effect["contract"]
        return (all(probe["binding"][k] == scope[k] for k in
                    ("family", "instance", "unit", "capacity", "source", "before"))
                and probe["alternatives"] == [dict(definition=a["definition"], value=a["value"])
                                              for a in effect["branches"]
                                              if a["applicable"] == "proven" and a["value"] is not None])
    return False


def verify_batch(decision, check, event, prior, response, heads=None, local=None, *, service=None):
    batch = decision["query_batch"]
    before, action = event["before_ref"], event["action"]
    require(decision["unified_cognition_version"] == 1 and event["completion"] == "confirmed"
            and before == batch["before"] == decision["before_ref"] and context(prior) == batch["context"]
            and action == decision["action"] == check["action"] and check["event_ref"] == event["event_id"]
            and batch["changed"] is (batch["without"]["action"] != action), "Changed query prefix or command")
    frame = prior["frame"][-1]
    groups = None
    attempts = {a["id"]: a for a in batch["attempts"]}
    require(len(attempts) == len(batch["attempts"]), "Repeated evaluation")
    for key, row in attempts.items():
        require(key == digest(row["request"]) and row["before"] == before and row["consumers"]
                and row["request"]["level"] == prior["levels_completed"] and row["version"] ==
                wire_hash(dict(context=batch["context"], bindings=row["bindings"], reason=row["reason"])),
                "Invalid question identity or input version")
        if heads is not None:
            old = heads.get(key)
            change = ("first" if not old else "blocker_changed" if old["reason"] != row["reason"] else
                      "inputs_changed" if old["version"] != row["version"] else "unchanged")
            require(row["attempt"] == (old["attempt"] + 1 if old else 1) and
                    row["previous"] == (old["before"] if old else None) and row["change"] == change,
                    "Broken query predecessor")
            due = None
            if row["reason"] != "ready":
                due = old["pending_since"] if old else None
                if due is None and row["reason"] == "missing_target_producer":
                    due = before
            require(row["pending_since"] == due, "Unverified second chance")
            heads[key] = dict(row)
        for b in row["bindings"]:
            require(b["action"]["id"] in prior["available_actions"] and
                    (b["reason"] != "missing_target_producer" or not b["producers"]),
                    "Missing-producer claim disagrees with binding")
            if local is not None:
                require(set(b["reads"]) <= local, "Transferred qualification or future read")
            for rejected in b["rejections"]:
                e = rejected["evidence"]
                if e is None:
                    continue
                cmd = b["action"]
                require(e["command"] == [cmd["id"], cmd.get("x", -1), cmd.get("y", -1)]
                        and e["before_ref"] == before and rejected["key"] in b["producers"] and
                        set(e["reads"]) <= set(b["reads"]), "Incorrect dimension dependencies")
                for effect in e["effects"]:
                    if effect["family"] not in {"count", "measurement"} or "search" not in effect:
                        continue
                    if groups is None:
                        groups = components(frame)
                    verify_quantity(effect, frame, groups, b["action"], prior["action_input"]["id"])
    readers = {r["id"]: r for r in batch["readers"]}
    require(len(readers) == len(batch["readers"]) and all(k == wire_hash(dict(
        before=before, action=r["action"], probe=r["probe"])) for k, r in readers.items()), "Reader digest changed")
    for row in attempts.values():
        for b in row["bindings"]:
            effects = [f for r in b["rejections"] if r["evidence"] and r["reason"] in
                       {"competing_measurement_successors", "unresolved_joint_output"}
                       for f in r["evidence"]["effects"]]
            for key in b["readers"]:
                reader = readers[key]
                require(reader["action"] == b["action"] and any(
                    matches_effect(reader["probe"], f) for f in effects), "Reader not derived from its rejected port")
    contracts = {c["question"]: c for c in decision["question_contracts"] if c["reason"] == "probe_blocked_query"}
    arbitration = decision["query_arbitration"] if batch["transfer"] else decision["task_arbitration"]
    if batch["transfer"]:
        choice = decision["target_revalidation"]["choice"]
        require(all(arbitration["choice"][k] == v for k, v in choice.items()), "Changed target experiment")
    from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking
    offered = [p for p in arbitration["candidates"] if p["ready"]]
    ranking = set(arbitration.get("ranking_ready", arbitration["ready"]))
    priority = frozen_history_priority(arbitration)
    for remove in (False, True):
        eligible = [p for p in offered if not remove or p["reason"] != "probe_blocked_query"]
        questions = {p["question"] for p in eligible}
        in_round = ranking & questions or questions
        if not remove:
            actual_round = in_round
        winner, _, _ = frozen_offer_ranking(
            eligible, in_round, arbitration["service_index"], priority=priority & questions,
            compatible=arbitration.get("service_vote_version") == 1, arbitration=arbitration)
        claimed = batch["without"] if remove else arbitration["choice"]
        require(all(winner[k] == claimed[k] for k in ("question", "action")),
                "Cannot reproduce action with and without blocked queries")
    require(action == arbitration["choice"]["action"], "Experiment command was replaced")
    candidates = [p for p in arbitration["candidates"] if p["reason"] == "probe_blocked_query"]
    require(len(candidates) == len(batch["proposals"]) and
            len({wire_hash(p["action"]) for p in candidates}) == len(candidates),
            "Missing or duplicated blocked-query proposal")
    require(any(o["question"] == batch["without"]["question"] and o["action"] == batch["without"]["action"]
                and o["reason"] != "probe_blocked_query" for o in arbitration["candidates"]),
            "Unknown no-query alternative")
    statuses = {}
    expected = []
    for p, offer in zip(batch["proposals"], candidates, strict=True):
        question = p["question"]
        subject = offer["subject"][-1]
        require(offer["source"] == "relation" and offer["control"] is False and offer["action"] == p["action"]
                and offer["question"] == question and p["selected"] is (question == arbitration["choice"]["question"])
                and p["served"] is (question in arbitration["served"] and p["action"] == action)
                and subject["before"] == before and subject["requests"] == p["requests"]
                and subject["readers"] == p["readers"] and subject["scope"] == digest(p["requests"])
                and p["requests"] == sorted(set(p["requests"])) and p["readers"] == sorted(set(p["readers"])),
                "Blocked-query proposal differs from arbitration")
        require(p["served"] is (question in contracts) and p["requests"] and all(
            k in attempts and any(b["action"] == p["action"] for b in attempts[k]["bindings"])
            for k in p["requests"]), "Wrong service for query")
        requested = {r for key in p["requests"] for b in attempts[key]["bindings"]
                     if b["action"] == p["action"] for r in b["readers"]}
        require(p["readers"] == sorted(requested), "Incomplete query reader union")
        reopened = [key for key in p["requests"] if attempts[key]["pending_since"] and any(
            b["readers"] and b["action"] == p["action"] for b in attempts[key]["bindings"])]
        require(subject["reopened"] == reopened, "Experiment took another question's turn")
        if service is not None:
            service.append(dict(question=question, action=p["action"], ready=offer["ready"],
                                in_round=offer["ready"] and question in actual_round, reopened=bool(reopened),
                                served=p["served"], selected=p["selected"]))
        if not p["served"]:
            continue
        c = contracts[question]
        require(action == p["action"] == c["action"] and c["subject"][-1]["requests"] == p["requests"]
                and c["subject"][-1]["readers"] == p["readers"] and question not in statuses,
                "Probe served on another command or twice")
        observations = []
        for key in p["readers"]:
            require(readers[key]["action"] == action and any(key in b["readers"] for q in p["requests"]
                    for b in attempts[q]["bindings"] if b["action"] == action), "Unbound reader")
            observations.append(dict(id=key, **read_probe(readers[key]["probe"], event, prior, response)))
        producer = (check["public_relation_feedback"] or {}).get("producer") if continuous(event, prior, response) else None
        outcomes = [request_outcome(attempts[k], action, observations, producer) for k in p["requests"]]
        status = outcome_status(observations, any(o["status"] == "producer_observed" for o in outcomes))
        expected.append(dict(question=question, requests=p["requests"], event=event["event_id"],
                             observations=observations, outcomes=outcomes, status=status))
        for outcome in outcomes:
            if heads is not None and outcome["status"] in ("separated", "neither"):
                heads[outcome["id"]]["pending_since"] = None
        statuses[question] = ("pending" if status == "unresolved" else "resolved", status)
    require(statuses.keys() == contracts.keys() and expected == check["query_results"],
            "Query settlement differs from original public observations")
    if heads is not None and not continuous(event, prior, response):
        heads.clear()
    return statuses


def prefix_events(public, prefix):
    """Pin the audit to a previously verified ledger while a live solver keeps appending."""
    paths = ordered_event_paths(public)[:len(prefix)]
    require(len(paths) == len(prefix), "Incomplete public prefix")
    events = []
    for path, row in zip(paths, prefix, strict=True):
        event = load(path)
        require(path.stem == event["event_id"] == row["event"] and event["sequence"] == row["sequence"]
                and event["response_blob"] == row["response"] and event["command_ref"] == row["command"],
                "Query audit and window audit disagree on the receipt prefix")
        events.append(event)
    return events


def audit(public, *, prefix=None):
    session = load(public / "learning/session.json")
    check_protocol(session, configured=1)
    heads, local, trace, isolated = {}, set(), [], {}
    prior = previous = previous_event = None
    events = (sorted((load(p) for p in (public / "events").glob("*.json")), key=lambda e: e["sequence"])
              if prefix is None else prefix_events(public, prefix))
    for event in events:
        check_event_names(event)
        ref = event["event_id"]
        require(event["before_ref"] == previous and ref not in local and event["completion"] == "confirmed",
                "Duplicate or disconnected event")
        response = json.loads(public_blob(public, event["response_blob"]))
        check_command_binding(public, event, response["game_id"],
                              previous=(previous_event, prior) if previous_event else None)
        previous_event = event
        action = event["action"]
        reply = response["action_input"]
        require(reply["id"] == action["id"] and (reply["id"] != 6 or all(
            action[k] == reply["data"][k] for k in ("x", "y"))), "Incorrect command echo")
        if not action["id"]:
            heads.clear()
        else:
            name = event["command_ref"] + ".json"
            decision = load(public / "decisions" / name, event["dispatch"]["decision_sha256"])
            decision = expand_effect_question_lists(public, decision)
            check = read_public_check(public, name)
            if "query_batch" not in decision:
                prediction = load(public / "predictions" / name, event["dispatch"]["prediction_sha256"])
                raw = "verify_public_parameter_in_isolated_cognitive_scope" in prediction.get("assumptions", ())
                check_protocol(session, decision, raw)
                if raw:
                    isolated[ref] = action
                if not continuous(event, prior, response):
                    heads.clear()
                local.add(ref)
                previous, prior = ref, response
                continue
            check_protocol(session, decision)
            service = [] if prefix is not None else None
            statuses = verify_batch(decision, check, event, prior, response, heads, local, service=service)
            batch = decision["query_batch"]
            for q in check["question_settlement"]["questions"]:
                if q["question"] in statuses:
                    require(statuses.pop(q["question"]) == (q["status"], q["reason"]), "Wrong service outcome")
            require(not statuses, "Lost a probe settlement")
            trace.append(dict(event=ref, action=action, changed=batch["changed"], without=batch["without"]["action"],
                              attempts=[dict(id=a["id"], use=a["request"]["use"], attempt=a["attempt"],
                                             consumers=len(a["consumers"]), reason=a["reason"], change=a["change"],
                                             action=a["request"].get("action", a["request"].get("layout", {})).get("id"))
                                        for a in batch["attempts"]],
                              proposals=len(batch["proposals"]), selected=sum(p["selected"] for p in batch["proposals"]),
                              answers=check["query_results"], levels=response["levels_completed"]))
            if prefix is not None:
                arbitration = decision["query_arbitration"] if batch["transfer"] else decision["task_arbitration"]
                trace[-1].update(primary=arbitration["choice"]["reason"], service=service,
                                 served=sum(p["served"] for p in batch["proposals"]))
        local.add(ref)
        previous, prior = ref, response
    require(events, "No confirmed events")
    return dict(**({"isolated_dispatches": isolated} if prefix is not None else {}),
                actions=len(trace), proposals=sum(r["proposals"] for r in trace),
                selected=sum(r["selected"] for r in trace), changed=sum(r["changed"] for r in trace),
                results=Counter(q["status"] for r in trace for q in r["answers"]), trace=trace)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.path) if args.path.is_dir() else historical(load(args.path)), indent=2))
