"""Verify a native motion-role fixture and reject changes to its evidence."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import sys

from scripts.v14_public_validation import checked_question_outcomes, record_learning_change
from scripts.v14_click_binding import checked_click_binding
from scripts.v14_control_qualification import checked_control_results
from scripts.v14_role_binding import checked_role_bindings, checked_shared_role_control
from tests.bench.v14_program_process import CoverageHistory, select_frozen_offer


def replay(rows, *, controls=False, clicks=False, joint_roles=False, control_steps=None):
    by_id = {row["event"]["event_id"]: row for row in rows}
    coverage, history, counts = CoverageHistory(), {}, Counter()
    registry = {} if controls else None
    groups = {}
    prior = None

    def receipt(ref):
        return by_id[ref]["event"], by_id[ref]["response"]

    for row in rows:
        event, response, decision, check, prediction = (
            row[key] for key in ("event", "response", "decision", "check", "prediction"))
        if event["action"]["id"]:
            if clicks:
                checked_click_binding(decision, check, event, prior, response, required=True)
            answers = checked_role_bindings(decision, check, event, prior, response, receipt,
                lambda ref: by_id[ref]["check"], coverage, {}, history, enabled=True, control_grants=registry,
                clicked_roles=clicks, joint_roles=joint_roles, recursive="role_readout_scopes" in decision)
            scopes, selected, withdrawals = {}, None, []
            if controls:
                ref = event["event_id"]
                groups[ref] = (decision.get("repeat_confirmation") or {}).get("group", ref)
                if arbitration := decision.get("task_arbitration"):
                    compatible=arbitration.get("service_vote_version")==1
                    choice = select_frozen_offer([p for p in arbitration["candidates"] if p["ready"]],
                        set(arbitration["ranking_ready"] if compatible else arbitration["ready"]),arbitration["service_index"],
                        compatible=compatible,arbitration=arbitration,check_report=True)
                    if choice != arbitration["choice"] or choice["action"] != event["action"]:
                        raise ValueError("The stored ready questions select a different command")
                    selected=choice["question"]
                scopes = checked_control_results(decision, check, prediction, event, prior, response, (), (),
                    receipt=receipt, registry=registry, groups=groups, before_typed=(), typed=(), role_bindings=answers)
                withdrawals = checked_shared_role_control(decision, check, answers, registry)
                if control_steps is not None:
                    from scripts.v19_control_lineages import control_step
                    control_steps.append(dict(event=ref, control_evidence=control_step(
                        event, decision, answers, scopes, withdrawals)))
            outcomes = checked_question_outcomes(decision, check, event, prior, response, (), (),
                prediction=prediction, role_bindings=answers, control_uses=scopes)
            counts.update(outcomes[q][1] for q in answers)
            changes = []
            for answer in answers.values():
                if answer["previous"] != answer["current"]:
                    scope = answer["scope"]
                    record_learning_change(changes, event["event_id"], "motion_role_binding", scope, scope,
                        answer["previous"], answer["current"], answer)
            if controls:
                output = []
                for question,scoped in scopes.items():
                    verified = scoped["receipt"]
                    if not scoped["verified"]:
                        raise ValueError("Control lacks a publicly readable receipt")
                    if question==selected and verified["grant"] and verified["status"] == "supported":
                        output.append(verified["scope"])
                        counts["verified_role_control_uses"] += 1
                    if verified["admitted"]:
                        counts["verified_grants"] += 1
                        record_learning_change(changes, ref, "control_qualification", verified["question"],
                            verified["scope"], "unqualified", "qualified", verified["admitted"])
                    if verified["withdrawal"]:
                        withdrawals = [dict(scope=verified["scope"], question=verified["question"],
                                            withdrawal=verified["withdrawal"]), *withdrawals]
                for row in withdrawals:
                    counts["verified_withdrawals"] += 1
                    record_learning_change(changes, ref, "control_qualification", row["question"], row["scope"],
                        "qualified", "withdrawn", row["withdrawal"])
                if output != check.get("confirmed_control_outputs", []):
                    raise ValueError("Control output did not come from a qualified adoption")
            if changes != check.get("role_changes", []):
                raise ValueError("Independent reader found a different learning change")
            coverage.consume(event, decision, check, prior, response)
        else:
            coverage.previous = None
        prior = response
    return counts


def role_candidate(row):
    return next(p for p in row["decision"]["task_arbitration"]["candidates"] if "role_binding_probe" in p)


def main():
    rows = json.loads(Path(sys.argv[1]).read_bytes())
    expected = dict(role_binding_unread=1, role_binding_distinguished=3, awaiting_distinct_role_confirmation=2,
        role_binding_confirmed=2, role_binding_conflicted=1, role_binding_ambiguous=6, role_motion_refuted=1)
    counts = replay(rows)
    if counts != expected:
        raise AssertionError(counts)
    first = next(i for i, row in enumerate(rows) if row["event"]["event_id"] == "first")
    child = next(i for i, row in enumerate(rows) if row["event"]["event_id"] == "measure-vacancy")
    fresh = next(i for i, row in enumerate(rows) if row["event"]["event_id"] == "fresh-vacancy")

    def credit_ambiguous(row):
        role_candidate(row)["role_binding_probe"]["validation"]["reads"].append("prior-ambiguous")

    def lose_refinement(row):
        del role_candidate(row)["role_binding_probe"]["residual"]

    def replace_parent(row):
        role_candidate(row)["role_binding_probe"]["residual"]["material"]["parents"] = ["first"]

    def replace_location(row):
        role_candidate(row)["role_binding_probe"]["residual"]["material"]["locations"][0] = [0, 0]

    def inflate_rank(row):
        role_candidate(row)["separation"] += 1

    def replace_training(rows):
        rows[1]["response"]["frame"] = rows[0]["response"]["frame"]

    def replace_observation(rows):
        rows[first]["response"]["frame"] = rows[first - 1]["response"]["frame"]

    def drop_reader(row):
        row["decision"]["question_contracts"].remove(next(
            c for c in row["decision"]["question_contracts"] if "role_binding_probe" in c))

    def duplicate_rank(row):
        row["decision"]["task_arbitration"]["candidates"].append(deepcopy(role_candidate(row)))

    def remove_prediction_reads(row):
        row["prediction"]["event_reads"].clear()

    mutations = (
        (inflate_rank, first), (replace_training, None), (replace_observation, None),
        (drop_reader, first), (duplicate_rank, first), (remove_prediction_reads, first),
        (replace_parent, child), (replace_location, child), (remove_prediction_reads, child),
        (credit_ambiguous, fresh), (lose_refinement, fresh), (remove_prediction_reads, fresh),
    )
    for mutate, index in mutations:
        tampered = deepcopy(rows)
        mutate(tampered if index is None else tampered[index])
        try:
            replay(tampered)
        except ValueError:
            continue
        raise AssertionError(f"Accepted altered evidence: {mutate.__name__}")
    print(json.dumps(dict(outcomes=counts, rejected_mutations=len(mutations)), sort_keys=True))


if __name__ == "__main__":
    main()
