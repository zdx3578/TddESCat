"""Independently replay the native projected distinction fixture."""
from copy import deepcopy
import json
from pathlib import Path
import sys

from scripts.v14_public_validation import (
    checked_question_outcomes, checked_receipt_learning, record_projected_learning, response_context, semantic_digest,
)
from tests.bench.v14_policy_evidence import (
    checked_projected_continuations, checked_projected_distinction, checked_projected_receipt_learning, checked_projected_successor_reviews,
    checked_projection_refutation_reads, observable_successor, preparation_receipt_reader,
)


def replay(run, *, require_successors=False, continuations=None, prepared=None, refutations=None, separators=None,
           require_census=False):
    raw = {row["event"]["event_id"]: (row["event"], row["response"]) for row in run["raw"]}
    prepared = {} if prepared is None else prepared
    results = []
    visits={}
    if require_census:
        for ref,(descriptor,_) in raw.items():
            if descriptor["action"]["id"] and descriptor["before_ref"]:
                source=raw[descriptor["before_ref"]][1]
                visits.setdefault(response_context(source),[]).append(ref)
    events = list(raw.values())[-len(run["steps"]):]
    for (event, after), step in zip(events, run["steps"], strict=True):
        prior = raw[event["before_ref"]][1]
        decision, check, prediction = (step[k] for k in ("decision", "check", "prediction"))
        receipt_census=preparation_receipt_reader(visits,raw.__getitem__,event["sequence"]) if require_census else None
        if continuations is not None:
            continuations.extend(checked_projected_continuations(decision,event,prior,raw.__getitem__,prepared,None,
                receipt_census=receipt_census))
        outcomes = checked_projected_distinction(decision, check, prediction, event, prior, after,
                                                  raw.__getitem__, prepared, required=True,
                                                  require_successors=require_successors,refutations=refutations,
                                                  receipt_census=receipt_census,require_census=require_census)
        answer = checked_question_outcomes(decision, check, event, prior, after, (), [], receipt=raw.__getitem__,
                                            prediction=prediction, projected_distinctions=outcomes)
        if separators is not None:
            gains=checked_projected_receipt_learning(decision,check,event,outcomes,refutations,separators)
            changes=[]
            record_projected_learning(changes,event["event_id"],gains)
            proof=step["proof"]
            learned=checked_receipt_learning(event,proof["learning"],changes)
            assert proof["control"]==[] and proof["verdict"]==("L" if learned else "F")
        results.append((event["event_id"], answer[step["question"]][1]))
    return results


def replace_proof_digest(step):
    decision = step["decision"]
    note = decision["policy"]
    digest = note["preparation_sha256"] = semantic_digest(note["preparation"])
    contract, = [c for c in decision["question_contracts"] if c.get("projected_distinction")]
    proposals = [p for p in decision["task_arbitration"]["candidates"] if p["question"] == contract["question"]]
    mark = contract["projected_distinction"]
    mark["digest"] = digest
    identity = [contract["subject"], mark["question"], mark["phase"], digest, mark["node"]]
    contract["question"] = semantic_digest(["public_goal", identity])
    for p in proposals:
        p["projected_distinction"] = mark
        p["question"] = contract["question"]


def mutation_checks(run):
    def change_policy(edit):
        target = deepcopy(run)
        step = target["steps"][0]
        edit(step["decision"]["policy"]["preparation"])
        replace_proof_digest(step)
        return target

    branch = change_policy(lambda p: p["nodes"][0]["branches"].pop())
    witness = change_policy(lambda p: p["nodes"][0]["scopes"][0]["versions"].pop("rb1"))
    rank = change_policy(lambda p: p["nodes"][0].update(rank=2))
    wrong_read = deepcopy(run)
    wrong_read["steps"][0]["prediction"]["event_reads"].remove("rb2")
    forced_branch = deepcopy(run)
    raw_answer = forced_branch["steps"][0]["check"]["abstraction_feedback"]
    raw_answer["next_node"] += 1
    changed_target = deepcopy(run)
    changed_target["steps"][-1]["decision"]["policy"]["command"][0] = 4
    for variant, required_error in ((branch, "successor branch"), (witness, "public witness"), (rank, "decreasing rank"),
                                    (wrong_read, "event reads"), (forced_branch, "public successor"),
                                    (changed_target, "confirmed preparation")):
        try:
            replay(variant)
        except ValueError as error:
            if required_error not in str(error):
                raise
        else:
            raise AssertionError(f"Accepted mutation of {required_error}")
    return 6


def observable_successor_cases(packet):
    continuations = [] if packet.get("continuation_readiness") else None
    prepared = {}
    assert replay(packet["prepared"], require_successors=True, continuations=continuations, prepared=prepared) == [
        ("confirmed-preparation", "experiment_preparation_confirmed"), ("prepared-observation", "prepared_distinction_observed")]
    refutations={}
    assert replay(packet["direct"], require_successors=True, refutations=refutations) == [
        ("direct-observation", "direct_distinction_observed")]
    assert replay(packet["unread"], require_successors=True) == [("direct-observation", "direct_distinction_unread")]
    assert replay(packet["boundary"], require_successors=True) == [("left-scene", "direct_distinction_unread")]

    def replace_candidate_support(run):
        step = run["steps"][0]
        decision = step["decision"]
        note = decision["policy"]
        note["comparisons"][0]["successors"][0]["actions"] = [4]
        note["question"] = semantic_digest([note["goal"]["definition"], note["command"], note["comparisons"]])
        contract, = [c for c in decision["question_contracts"] if c.get("projected_distinction")]
        old = contract["question"]
        marker = contract["projected_distinction"]
        marker["question"] = note["question"]
        contract["question"] = semantic_digest(["public_goal",
            [contract["subject"], marker["question"], marker["phase"], marker["digest"], marker["node"]]])
        for p in decision["task_arbitration"]["candidates"]:
            if p["question"] == old:
                p.update(question=contract["question"], projected_distinction=marker)

    mutations = [
        ("direct", lambda r: r["raw"][-1]["response"].update(available_actions=[1]), "public successor and legal actions"),
        ("direct", lambda r: r["steps"][0]["check"]["abstraction_feedback"]["successor"].update(actions=[1]),
         "public successor and legal actions"),
        ("direct", replace_candidate_support, "support of a competing prediction"),
        ("direct", lambda r: r["steps"][0]["prediction"]["event_reads"].remove("left-witness"), "original event reads"),
        ("direct", lambda r: r["steps"][0]["decision"]["question_contracts"].clear(), "lost its frozen service question"),
        ("unread", lambda r: r["steps"][0]["check"]["abstraction_feedback"].update(status="resolved"),
         "public successor and legal actions"),
    ]
    for case, mutate, reason in mutations:
        changed = deepcopy(packet[case])
        mutate(changed)
        try:
            replay(changed, require_successors=True)
        except ValueError as error:
            if reason in str(error):
                continue
            raise
        raise AssertionError(f"Accepted mutation of {reason}")
    result = dict(cases=4, projected_distinctions=2, pending=2, mutations_rejected=len(mutations))
    if continuations is None:
        return result
    served, = continuations
    assert served["served"] and served["action"] == served["selected_action"] == {"id": 5}
    before = next(row for row in packet["prepared"]["raw"]
                  if row["event"]["event_id"] == served["previous"])
    decision, raw = (packet["unserved"][k] for k in ("decision","raw"))

    def check_unserved(current):
        return checked_projected_continuations(current,raw["event"],before["response"],
            {before["event"]["event_id"]: (before["event"],before["response"])}.__getitem__,prepared,None)

    unserved, = check_unserved(decision)
    assert not unserved["served"] and unserved["action"] == {"id": 5} and unserved["selected_action"] == {"id": 2}
    assert (unserved["original_question"], unserved["node"], unserved["inputs"]) == (
        served["original_question"], served["node"], served["inputs"])
    arb = decision["task_arbitration"]
    candidate_index = next(i for i,p in enumerate(arb["candidates"]) if p["question"]==unserved["question"])
    wrong_predecessor = deepcopy(decision)
    wrong_predecessor["task_arbitration"]["candidates"][candidate_index]["projected_distinction"]["previous"] = "another"
    wrong_origin = deepcopy(decision)
    wrong_origin["task_arbitration"]["candidates"][candidate_index]["projected_distinction"]["origin"] = "another"
    missing_slot = deepcopy(decision)
    missing_slot["task_arbitration"]["branch_continuations"].clear()
    falsely_parked = deepcopy(decision)
    falsely_parked["task_arbitration"]["candidates"][candidate_index]["ready"] = False
    false_service = deepcopy(decision)
    false_service["task_arbitration"]["served"].append(unserved["question"])
    additional = [
        (wrong_predecessor, "preceding confirmed receipt"), (wrong_origin, "frozen experiment"),
        (missing_slot, "service slot"), (falsely_parked, "service slot"),
        (false_service, "actual frozen question"),
    ]
    for mutated, reason in additional:
        try:
            check_unserved(mutated)
        except ValueError as error:
            if reason in str(error):
                continue
            raise
        raise AssertionError(f"Accepted mutation of {reason}")
    result=dict(result, continuations=[served, unserved], mutations_rejected=len(mutations)+len(additional))
    if "successor_review" in packet:
        result.update(successor_review_cases(packet,refutations))
    if packet.get("learning_receipts"):
        result.update(projected_learning_cases(packet))
    if "refutation_preparation" in packet:
        result.update(projected_refutation_preparation(packet["refutation_preparation"],refutations))
    if "preparation_census" in packet:
        result.update(projected_preparation_census(packet["preparation_census"]))
    return result


def projected_refutation_preparation(run, refutations):
    observed=[]
    expected=[("route-first","experiment_preparation_confirmed"),
              ("route-second","experiment_preparation_confirmed"),
              ("route-final","prepared_distinction_observed")]
    assert replay(run,require_successors=True,continuations=observed,refutations=dict(refutations))==expected
    assert [r["event"] for r in observed]==["route-second","route-final"] and all(r["served"] for r in observed)
    ref="direct-observation"
    key=f"projection-refutation:{ref}"

    def change_digest(fixture):
        first=fixture["steps"][0]
        proof=first["decision"]["policy"]["preparation"]
        scope,=(s for node in proof["nodes"] for s in node["scopes"] if key in s["versions"])
        assert scope["versions"][ref]==ref
        scope["versions"][key]="0"*64
        replace_proof_digest(first)

    def drop_read(fixture):
        fixture["steps"][1]["prediction"]["event_reads"].remove(ref)

    for mutate,reason in ((change_digest,"verified successor refutation"),(drop_read,"original event reads")):
        changed=deepcopy(run)
        mutate(changed)
        try:
            replay(changed,require_successors=True,refutations=dict(refutations))
        except ValueError as error:
            if reason not in str(error):
                raise
        else:
            raise AssertionError(f"Accepted mutation of {reason}")
    raw={row["event"]["event_id"]:(row["event"],row["response"]) for row in run["raw"]}
    event, _=raw["route-first"]
    prior=raw[event["before_ref"]][1]
    scope=deepcopy(refutations[ref]["scopes"][0])
    scope["history"]=[3]
    try:
        checked_projection_refutation_reads({key:semantic_digest(refutations[ref])},scope,[5,-1,-1],
                                           event,prior,raw.__getitem__,refutations)
    except ValueError as error:
        if "outside its input scope" not in str(error):
            raise
    else:
        raise AssertionError("Accepted a successor refutation from another history")
    return dict(refutation_preparation=expected,refutation_mutations_rejected=3)


def projected_preparation_census(run):
    expected=[("census-first","experiment_preparation_confirmed"),
              ("census-second","experiment_preparation_confirmed"),
              ("census-third","experiment_preparation_confirmed"),
              ("census-final","prepared_distinction_observed")]
    continuations=[]
    assert replay(run,require_successors=True,require_census=True,continuations=continuations)==expected
    assert continuations[0]["event"]=="census-second" and continuations[0]["action"]=={"id":2}
    assert len(continuations)==3 and all(row["served"] for row in continuations)

    def shorten_receipts(case):
        step=case["steps"][0]
        scope=step["decision"]["policy"]["preparation"]["nodes"][0]["scopes"][0]
        scope["receipts"].clear()
        replace_proof_digest(step)

    def forget_read(case):
        case["steps"][0]["prediction"]["event_reads"].remove("census-seed")

    def downgrade(case):
        step=case["steps"][0]
        step["decision"]["policy"]["preparation"]["receipt_transition_contract"]=2
        replace_proof_digest(step)

    def insert_comparable_branch(case):
        raw=case["raw"]
        start=next(i for i,row in enumerate(raw) if row["event"]["event_id"]=="census-start")
        original=[deepcopy(row) for row in raw[start:start+3]]
        original[0]["response"]["frame"]=deepcopy(raw[0]["response"]["frame"])
        prior=raw[start]["event"]["before_ref"]
        for i,row in enumerate(original):
            observed=f"omitted-branch-{i}"
            row["event"].update(event_id=observed,before_ref=prior)
            prior=observed
        original[-1]["response"]["available_actions"]=[4]
        raw[start]["event"]["before_ref"]=prior
        for row in raw[start:]:
            row["event"]["sequence"]+=len(original)
        raw[start:start]=original

    for change,reason in ((shorten_receipts,"changed its comparable original receipts"),
                          (forget_read,"original event reads"),
                          (downgrade,"Unknown preparation receipt contract"),
                          (insert_comparable_branch,"omitted or unverified public successor")):
        changed=deepcopy(run)
        change(changed)
        try:
            replay(changed,require_successors=True,require_census=True)
        except ValueError as exc:
            if reason not in str(exc):
                raise
        else:
            raise AssertionError(f"Accepted mutation of {reason}")
    return dict(preparation_census=expected,census_mutations_rejected=4)


def successor_review_cases(packet,refutations):
    unknown={}
    assert replay(packet["preparation_boundary"],require_successors=True,refutations=unknown)==[
        ("preparation-unread","experiment_preparation_unread")]
    assert not unknown
    use=packet["successor_review"]
    raw={row["event"]["event_id"]:(row["event"],row["response"]) for row in
         packet["direct"]["raw"]+use["raw"]}
    event,after=raw["alternate-use"]
    prior=raw[event["before_ref"]][1]

    def verify(decision,prediction):
        return checked_projected_successor_reviews(decision,prediction,event,prior,raw.__getitem__,refutations,None)

    review,=verify(use["decision"],use["prediction"])
    assert review["selected"]["successor"]==observable_successor(after)
    assert [o["event"] for o in review["outcomes"] if o["event"] is not None]==["direct-observation"]
    changes=[]
    wrong_boundary=deepcopy(use)
    wrong_boundary["decision"]["projected_successor_reviews"][0]["actions"]=[5]
    changes.append((wrong_boundary,"public input or command"))
    wrong_output=deepcopy(use)
    wrong_output["decision"]["projected_successor_reviews"][0]["outcomes"][0]["successor"]["actions"]=[2]
    changes.append((wrong_output,"matching confirmed contradiction"))
    omitted=deepcopy(use)
    omitted["prediction"]["event_reads"].clear()
    changes.append((omitted,"preceding counterexample reads"))
    stale=deepcopy(use)
    rejected=review["outcomes"][0]
    claim=stale["decision"]["projection"]
    claim.update(rule=rejected["rule"],mechanism=rejected["mechanism"],projected_sha256=rejected["successor"]["frame"])
    claim["coverage"]["next_actions"]=rejected["successor"]["actions"]
    changes.append((stale,"refuted whole successor"))
    false_selection=deepcopy(use)
    false_selection["decision"]["projected_successor_reviews"][0]["selected"]=rejected
    changes.append((false_selection,"excluded or contested successor"))
    no_positive=deepcopy(use)
    no_positive["decision"]["projection"]["coverage"]["reads"].clear()
    changes.append((no_positive,"consistent positive receipts"))
    for changed,reason in changes:
        try:
            verify(changed["decision"],changed["prediction"])
        except ValueError as error:
            if reason in str(error):
                continue
            raise
        raise AssertionError(f"Accepted mutation of {reason}")
    return dict(scope_review_mutations_rejected=len(changes), surviving_rule=review["selected"]["rule"],
                refutation="direct-observation", actual_action=event["action"])


def projected_learning_cases(packet):
    refutations,separators={},set()
    cases=("prepared","repeated_separator","direct","repeated_refutation","failed_preparation","preparation_boundary")
    verdicts={}
    for key in cases:
        completed=replay(packet[key],require_successors=True,refutations=refutations,separators=separators)
        for (event,_),step in zip(completed,packet[key]["steps"],strict=True):
            verdicts[event]=step["proof"]["verdict"]
    if "failed_preparation_version" in packet:
        assert semantic_digest(refutations["prepare-outside-scope"])==packet["failed_preparation_version"]
    assert verdicts=={"confirmed-preparation":"F","prepared-observation":"L","separator-repeat":"F",
                      "direct-observation":"L","independent-support":"F","prepare-outside-scope":"L",
                      "preparation-unread":"F"}

    def reject_learning(run,phrase,earlier=None):
        refutations,separators={},set()
        if earlier is not None:
            replay(packet[earlier],require_successors=True,refutations=refutations,separators=separators)
        try:
            replay(run,require_successors=True,refutations=refutations,separators=separators)
        except ValueError as error:
            if phrase in str(error):
                return
            raise
        raise AssertionError(f"Accepted mutation of {phrase}")

    omitted=deepcopy(packet["direct"])
    omitted["steps"][0]["check"]["projected_learning"].clear()
    reject_learning(omitted,"newly answered scoped queries")
    wrong_scope=deepcopy(packet["direct"])
    wrong_scope["steps"][0]["check"]["projected_learning"][0]["scope"]["history"]=[5]
    reject_learning(wrong_scope,"newly answered scoped queries")
    repeated=deepcopy(packet["repeated_refutation"])
    gain=deepcopy(packet["direct"]["steps"][0]["check"]["projected_learning"][0])
    gain.update(event="independent-support",question=repeated["steps"][0]["question"])
    repeated["steps"][0]["check"]["projected_learning"]=[gain]
    reject_learning(repeated,"newly answered scoped queries",earlier="direct")
    signed=deepcopy(packet["direct"])
    signed["steps"][0]["proof"]["learning"]["changes"][0]["after"]="wrong-meaning"
    reject_learning(signed,"independently re-read query changes")
    return dict(projected_learning_verdicts=verdicts,learning_mutations_rejected=4)


def projection_roster_cases(packet):
    from tests.bench.program_audit import audit_projection_record
    from tests.bench.autonomous_audit import require

    events = {r["event"]["event_id"]: (r["event"], r["raw"]) for r in packet["events"]}

    def audit(step):
        event, response = events[step["ref"]]
        _, before = events[event["before_ref"]]
        audit_projection_record(step["claim"], step["feedback"], before, response, events, event)

    for step in packet["steps"]:
        audit(step)
    _, correct, contrary = packet["steps"]
    require(correct["feedback"]["matching"] and not contrary["feedback"]["matching"], "observed_menu_result")
    for modify, reason in (
        (lambda step: step["claim"]["coverage"].update(next_actions=[3]), "projection_action_read"),
        (lambda step: step["feedback"].update(outcome="unresolved"), "projection_separate_frame_evidence"),
        (lambda step: step["feedback"].update(matching=True), "projection_observed_difference"),
    ):
        changed = deepcopy(contrary)
        modify(changed)
        try:
            audit(changed)
        except (AssertionError, ValueError) as error:
            if reason in str(error):
                continue
            raise
        raise AssertionError(reason)
    return dict(successor_receipts=3, mutations_rejected=3)


def goal_plan_cases(packet):
    """Recover the original, repeated and withdrawn preparation from raw outcomes."""
    from scripts.v14_control_qualification import checked_goal_plan_step, checked_goal_recheck

    def verify(data):
        seen, resumed, statuses = {}, [], []
        for row in data["packets"]:
            event, decision = row["event"], row["decision"]
            ref, before = event["event_id"], event["before_ref"]
            record, prior = data["records"][ref], data["records"][before]
            response, action = record["response"], event["action"]
            if (ref in seen or event != record["event"] or prior["event"]["event_id"] != before
                    or prior["event"]["sequence"] + 1 != event["sequence"] or event["completion"] != "confirmed"
                    or action["id"] not in prior["response"]["available_actions"]
                    or action != response["action_input"] or action != decision["task_arbitration"]["choice"]["action"]):
                raise ValueError("Changed the action, its predecessor or its receipt")
            previous = seen.get(before, {})
            linked = checked_goal_recheck(decision, row["prediction"], event, prior["event"],
                                          previous.get("decision", {}), previous.get("check", {}))
            if linked is not None:
                resumed.append(linked["reason"])
            plan = decision.get("policy") or {}
            if "goal_plan" in plan:
                head = checked_goal_plan_step(plan, decision["projection"], action, prior["response"], event)
                control = row["check"]["control_qualification"]
                actual = dict(observable_successor(response), level=response["levels_completed"])
                matches = all(head[key] == value for key, value in actual.items())
                status = "supported" if matches else "refuted"
                observed = control["result"]["successor"]
                if (any(observed[key] != value for key, value in actual.items())
                        or observed["state"] != response["state"] or status != control["status"]
                        or matches != (control.get("withdrawal") is None)):
                    raise ValueError("Projected successor or withdrawal disagrees with the public outcome")
                statuses.append(status)
            seen[ref] = row

        if (len(seen) != 6 or statuses != ["supported"] * 3 + ["refuted"]
                or resumed != ["offer_next_step", "offer_goal_action", "refuted"]):
            raise ValueError("Missing actual use, repeat or withdrawal of a public goal")
        return dict(actions=len(seen), preparations=len(statuses), rechecks=len(resumed))

    result = verify(packet)
    corruptions = (
        lambda rows: rows[1]["decision"]["public_goal_recheck"]["link"].update(event="unrelated"),
        lambda rows: rows[2]["decision"]["public_goal_recheck"]["link"].update(status="refuted"),
        lambda rows: rows[0]["decision"]["projection"]["coverage"].update(next_actions=[1]),
        lambda rows: rows[-2]["check"]["control_qualification"].update(withdrawal=None),
        lambda rows: rows[-2]["check"]["control_qualification"]["result"]["successor"].update(actions=[1, 2]),
        lambda rows: rows[-1]["decision"]["public_goal_recheck"].update(reason="offer_next_step"),
    )
    for edit in corruptions:
        damaged = deepcopy(packet)
        edit(damaged["packets"])
        try:
            verify(damaged)
        except ValueError:
            continue
        raise AssertionError("A changed public preparation or revoked step survived revalidation")
    return dict(result, mutations_rejected=len(corruptions))


def main(path):
    packet = json.loads(Path(path).read_text())
    if isinstance(packet, dict) and "records" in packet and "packets" in packet:
        print(json.dumps(goal_plan_cases(packet)))
        return
    if isinstance(packet, dict) and packet.get("observable"):
        print(json.dumps(observable_successor_cases(packet)))
        return
    if isinstance(packet, dict) and packet.get("projection_roster"):
        print(json.dumps(projection_roster_cases(packet)))
        return
    passed, refuted, *conditional = packet
    assert [reason for _, reason in replay(passed)] == ["experiment_preparation_confirmed"] * 3 + [
        "prepared_distinction_observed"]
    assert replay(refuted) == [("prepare-refuted", "experiment_preparation_refuted")]
    rejected = mutation_checks(passed)
    if conditional:
        foreign, reachable = conditional
        assert replay(foreign) == [("shared-prepare-1", "experiment_preparation_confirmed"),
                                   ("shared-refuted", "experiment_preparation_refuted")]
        assert replay(reachable) == [("shared-prepare-1", "experiment_preparation_confirmed"),
                                     ("shared-prepare-2", "experiment_preparation_confirmed")]
        nodes = foreign["steps"][0]["decision"]["policy"]["preparation"]["nodes"]
        foreign_node, = (n["id"] for n in nodes if n["belief"] == [5])
        for variant, step, edit in (
            (foreign, 1, lambda row: row.update(status="confirmed", next_node=foreign_node, next_states=[5])),
            (reachable, 0, lambda row: row.update(next_states=[2, 3])),
            (reachable, 1, lambda row: row.update(inputs=[3])),
        ):
            modified = deepcopy(variant)
            edit(modified["steps"][step]["check"]["abstraction_feedback"])
            try:
                replay(modified)
            except ValueError as error:
                if "public successor" not in str(error):
                    raise
            else:
                raise AssertionError("Accepted a changed concrete receipt transition")
            rejected += 1
    print(json.dumps(dict(cases=2 + len(conditional), confirmed_steps=3 + 3 * bool(conditional),
                          final_distinction=1, refuted_preparation=1 + bool(conditional), mutations_rejected=rejected)))


if __name__ == "__main__":
    main(sys.argv[1])
