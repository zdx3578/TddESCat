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
    from scripts.v19_control_lineages import control_report
    steps = []
    counts = replay(rows, controls=True, joint_roles=joint, control_steps=steps)
    summary = control_report(steps)
    if (summary["grants"] != 3 or len(summary["withdrawals"]) != 3
            or summary["refined_role_adoptions"] != 1
            or [r["event"] for r in summary["receipts"] if r.get("independent_adoption") and "refinement" in r]
            != ["vacancy-use"]):
        raise AssertionError("Lost a scoped role adoption or its original child")
    expected = dict(role_binding_distinguished=3, role_binding_confirmed=3, control_use_supported=7,
                    control_use_unread=2, control_use_refuted=2, role_binding_conflicted=1,
                    verified_grants=3, verified_role_control_uses=3, verified_withdrawals=3,
                    role_binding_ambiguous=2 if joint else 1)
    if not joint:
        expected["awaiting_distinct_role_confirmation"] = 1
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

    def residual_material(row):
        arb = row["decision"]["task_arbitration"]
        return next(p["role_binding_probe"]["residual"]["material"] for p in arb["candidates"]
                    if "residual" in p.get("role_binding_probe", {}))

    def mix_ports(row):
        bindings = residual_material(row)["bindings"]
        bindings[0][1] = bindings[1][1]

    mutations = (
        ("grant-2", drop_witness), ("apply-before-counterexample", move_grant),
        ("grant-2", omit_holding_role), ("refute-shared", omit_shared_reader),
        ("refute-shared", omit_shared_withdrawal), ("choose-alternative", change_next_winner),
        ("vacancy-grant", lambda r: control(r)["training"].remove("vacancy-parent")),
        ("vacancy-use", lambda r: control(r)["definition"]["target"].pop("residual")),
    )
    if joint:
        mutations += (("train-2", drop_joint_source), ("refute-selected", replace_mixed_read),
                      ("partly-unread", change_unread_case), ("vacancy-first", mix_ports),
                      ("vacancy-first", lambda r: residual_material(r)["cover"]["selected"].clear()))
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
