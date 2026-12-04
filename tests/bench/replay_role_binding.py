"""Verify a native motion-role fixture and reject changes to its evidence."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import sys

from scripts.v14_public_validation import checked_question_outcomes, record_learning_change
from scripts.v14_role_binding import checked_role_bindings
from tests.bench.v14_program_process import CoverageHistory


def replay(rows):
    by_id = {row["event"]["event_id"]: row for row in rows}
    coverage, history, counts = CoverageHistory(), {}, Counter()
    prior = None

    def receipt(ref):
        return by_id[ref]["event"], by_id[ref]["response"]

    for row in rows:
        event, response, decision, check, prediction = (
            row[key] for key in ("event", "response", "decision", "check", "prediction"))
        if event["action"]["id"]:
            answers = checked_role_bindings(decision, check, event, prior, response, receipt,
                lambda ref: by_id[ref]["check"], coverage, {}, history, enabled=True)
            outcomes = checked_question_outcomes(decision, check, event, prior, response, (), (),
                prediction=prediction, role_bindings=answers)
            counts.update(outcomes[q][1] for q in answers)
            changes = []
            for answer in answers.values():
                if answer["previous"] != answer["current"]:
                    scope = answer["scope"]
                    record_learning_change(changes, event["event_id"], "motion_role_binding", scope, scope,
                        answer["previous"], answer["current"], answer)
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
    expected = dict(role_binding_unread=1, role_binding_distinguished=2, awaiting_distinct_role_confirmation=1,
        role_binding_confirmed=1, role_binding_conflicted=1, role_binding_ambiguous=2, role_motion_refuted=1)
    counts = replay(rows)
    if counts != expected:
        raise AssertionError(counts)
    first = next(i for i, row in enumerate(rows) if row["event"]["event_id"] == "first")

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
