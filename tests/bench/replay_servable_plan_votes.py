"""Audit command ties and plan service using the original native proposals."""

from copy import deepcopy
import json
from pathlib import Path
import sys

from scripts.v14_public_validation import checked_service_votes
from tests.bench.check_real_public import frozen_offer_ranking
from tests.bench.v14_program_process import Fairness


def audit(data):
    prior = data["prior"]
    cases = [row["arbitration"] for row in data["cases"]]
    expected_winners = [3, 2, 2, 2, 3]
    for i, (packet, case, action) in enumerate(zip(data["cases"], cases, expected_winners, strict=True)):
        event = {"action": {"id": action}}
        expected_counts = {(row["action"]["id"], -1, -1): row["count"] for row in packet["expected"]}
        if i == 0:
            offered = [p for p in case["candidates"] if p["ready"]]
            first, _, counts = frozen_offer_ranking(offered, set(case["ready"]), case["service_index"])
            if first != case["choice"] or first["action"] != event["action"]:
                raise AssertionError("The historical replay lost its original ranking")
        else:
            counts = checked_service_votes(case, event, prior, required=True)
        if counts != expected_counts:
            raise AssertionError("The native and independent serviceable question counts differ")

    comparison = data["comparison"]
    if (comparison["tie_break"] != "more_servable_questions_then_lexicographic_public_action"
            or [r["ready_questions"] for r in comparison["rows"]] != [2, 3]
            or comparison["selection"]["action"] != {"id": 3}):
        raise AssertionError("Circuit evidence used a different tie count from ordinary dispatch")

    event, contracts, settlement = (data["receipt"][k] for k in ("event", "contracts", "settled"))
    round_check = Fairness()
    round_check.consume(event, dict(task_arbitration=cases[4], question_contracts=contracts),
                        dict(question_settlement=settlement), state=None)
    if [pending["source"] for pending in round_check.remaining.values()].count("program") != 1:
        raise AssertionError("The actual receipt consumed an unselected program")

    def pick_unservable(case):
        case["choice"] = next(p for p in case["candidates"] if p["source"] == "circuit" and p["action"] == {"id": 3})

    def serve_backup(case):
        case["served"].append(next(p["question"] for p in case["candidates"]
                                   if p["source"] == "program" and p["question"] not in case["served"]))

    def omit_plan_slot(case):
        next(p for p in case["candidates"] if p["source"] == "program").pop("planning_service")

    def duplicate_ready_count(case):
        case["ranking_ready"].append(case["ranking_ready"][-1])

    mutations = [
        (cases[2], 3, pick_unservable, "select a different public command"),
        (cases[4], 3, serve_backup, "served an incompatible set of plans"),
        (cases[2], 2, omit_plan_slot, "lacks its service contract"),
        (cases[2], 2, duplicate_ready_count, "changed the ready ranking set"),
        (cases[2], 2, lambda c: c.pop("service_vote_version"), "missing serviceable question vote contract"),
    ]
    for case, action, mutate, reason in mutations:
        altered = deepcopy(case)
        mutate(altered)
        try:
            checked_service_votes(altered, {"action": {"id": action}}, prior, required=True)
        except ValueError as error:
            if reason in str(error):
                continue
            raise
        raise AssertionError(f"Accepted altered service evidence: {reason}")
    return dict(winners=expected_winners, rejected_mutations=len(mutations))


if __name__ == "__main__":
    print(json.dumps(audit(json.loads(Path(sys.argv[1]).read_bytes())), sort_keys=True))
