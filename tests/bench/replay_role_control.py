"""Independently replay promotion, scoped control and its two withdrawal paths."""

from copy import deepcopy
import json
from pathlib import Path
import sys

from scripts.v14_control_qualification import primary_control_receipt
from tests.bench.replay_role_binding import replay


def main():
    rows = json.loads(Path(sys.argv[1]).read_bytes())
    joint = "--joint" in sys.argv[2:]
    counts = replay(rows, controls=True, joint_roles=joint)
    expected = dict(role_binding_distinguished=2, role_binding_confirmed=2, control_use_supported=5,
        control_use_unread=2, control_use_refuted=1, role_binding_conflicted=1,
        verified_grants=2, verified_role_control_uses=2, verified_withdrawals=2)
    if joint:
        expected["role_binding_ambiguous"] = 1
    else:
        expected.update(role_binding_ambiguous=1, role_binding_distinguished=3,
                        awaiting_distinct_role_confirmation=1, role_binding_confirmed=3,
                        verified_grants=3, verified_role_control_uses=3, verified_withdrawals=3,
                        control_use_supported=7, control_use_refuted=2)
    if counts != expected:
        raise AssertionError(counts)
    original = {row["event"]["event_id"]: row for row in rows}
    refuted, next_use = original["refute-selected"], original["choose-alternative"]
    passive = original["refute-shared"]
    if (refuted["event"]["action"] == next_use["event"]["action"] or
            primary_control_receipt(refuted["decision"],refuted["check"])["grant"] ==
            primary_control_receipt(next_use["decision"],next_use["check"])["grant"] or
            next_use["event"]["action"] != passive["event"]["action"]):
        raise AssertionError("The alternative confirmed action lost its original scope")

    def control(row):
        question=row["decision"]["task_arbitration"]["choice"]["question"]
        return next(c["control_use"] for c in row["decision"]["question_contracts"] if "control_use" in c and c["question"]==question)

    def drop_witness(row):
        control(row)["training"].remove("first-2")

    def move_grant(row):
        control(row)["grant"]["event"] = "second-2"

    def omit_holding_role(row):
        control(row)["definition"]["target"]["expected"].pop()

    def omit_shared_reader(row):
        row["decision"]["task_arbitration"]["shared_role_controls"].clear()

    def omit_shared_withdrawal(row):
        row["check"]["role_control_withdrawals"].clear()

    def change_next_winner(row):
        arb = row["decision"]["task_arbitration"]
        arb["choice"] = next(p for p in arb["candidates"] if p["source"] == "base")

    def drop_joint_source(row):
        row["check"]["evidence"]["effects"].pop()

    def replace_mixed_read(row):
        row["response"]["frame"] = original["apply-before-counterexample"]["response"]["frame"]

    def change_unread_case(row):
        arb = row["decision"]["task_arbitration"]
        probe = next(p["role_binding_probe"] for p in arb["candidates"] if "role_binding_probe" in p)
        next(c for c in probe["premise"]["cases"] if c["forecast"] == "unread")["forecast"] = "predicted"

    mutations = (
        ("grant-2", drop_witness), ("apply-before-counterexample", move_grant),
        ("grant-2", omit_holding_role), ("refute-shared", omit_shared_reader),
        ("refute-shared", omit_shared_withdrawal), ("choose-alternative", change_next_winner),
    )
    if joint:
        mutations += (("train-2", drop_joint_source), ("refute-selected", replace_mixed_read),
                      ("partly-unread", change_unread_case))
    else:
        mutations += (("vacancy-grant", lambda r: control(r)["training"].remove("vacancy-parent")),
                      ("vacancy-use", lambda r: control(r)["definition"]["target"].pop("residual")))
    for ref, mutate in mutations:
        tampered = deepcopy(rows)
        mutate(next(row for row in tampered if row["event"]["event_id"] == ref))
        try:
            replay(tampered, controls=True, joint_roles=joint)
        except ValueError:
            continue
        raise AssertionError(f"Accepted altered evidence: {mutate.__name__}")
    print(json.dumps(dict(outcomes=counts, rejected_mutations=len(mutations)), sort_keys=True))


if __name__ == "__main__":
    main()
