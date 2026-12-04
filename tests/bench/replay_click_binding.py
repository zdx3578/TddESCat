"""Verify recorded coordinate partitions, phase reads and a click-driven role control."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import sys

from scripts.v14_click_binding import checked_click_binding
from tests.bench.replay_role_binding import replay, role_candidate


def partitions(rows):
    classes, phases = Counter(), Counter()
    for before, row in zip(rows, rows[1:]):
        verified = checked_click_binding(row["decision"], row["check"], row["event"], before["response"],
                                         row["response"], required=True)
        if verified is not None:
            classes[verified["selected"]["kind"]] += 1
            phases.update(p["component"] for p in verified["phases"])
    return classes, phases


def role_control(rows):
    return replay(rows, controls=True, clicks=True)


def main():
    data = json.loads(Path(sys.argv[1]).read_bytes())
    partition_rows, role_rows = data["partition_rows"], data["role_rows"]
    classes, phases = partitions(partition_rows)
    if classes != dict(object=3, background=1, ambiguous=1, unread=1) or phases != dict(held=3, changed=1, unread=3):
        raise AssertionError((classes, phases))
    control = role_control(role_rows)
    expected = dict(role_binding_distinguished=1, role_binding_confirmed=1, control_use_supported=2,
                    control_use_refuted=1, verified_grants=1, verified_role_control_uses=1, verified_withdrawals=1)
    if control != expected:
        raise AssertionError(control)

    def count_background_as_role(row):
        count = row["decision"]["click_binding_domain"]["counts"]
        count["background"] -= 1
        count["object"] += 1

    def drop_parent(row):
        row["decision"]["click_binding_domain"]["selected"]["alternatives"].clear()

    def replace_component_change(row):
        row["check"]["click_binding"]["phases"][1]["component"] = "held"

    def read_across_scene(row):
        row["check"]["click_binding"]["phases"][0]["pixel"] = "held"

    def move_outer_click_onto_frame(row):
        row["decision"]["click_binding_domain"]["selected"]["point"] = [0, 0]

    def replace_trigger_source(row):
        role_candidate(row)["role_binding_probe"]["premise"]["trigger"]["source_point"] = [3, 2]

    def drop_clicked_role_proof(row):
        use = next(c["control_use"] for c in row["decision"]["question_contracts"] if "control_use" in c)
        use["training"].remove("revalidate")

    mutations = (
        (partitions, partition_rows, "object", count_background_as_role),
        (partitions, partition_rows, "enclosed", drop_parent),
        (partitions, partition_rows, "object", replace_component_change),
        (partitions, partition_rows, "level-boundary", read_across_scene),
        (partitions, partition_rows, "outside", move_outer_click_onto_frame),
        (role_control, role_rows, "distinguish", replace_trigger_source),
        (role_control, role_rows, "adopt", drop_clicked_role_proof),
    )
    for validate, rows, event, mutate in mutations:
        tampered = deepcopy(rows)
        mutate(next(row for row in tampered if row["event"]["event_id"] == event))
        try:
            validate(tampered)
        except ValueError:
            continue
        raise AssertionError(f"Accepted altered evidence: {mutate.__name__}")
    print(json.dumps(dict(coordinates=classes, component_phases=phases, control=control,
                          rejected_mutations=len(mutations)), sort_keys=True))


if __name__ == "__main__":
    main()
