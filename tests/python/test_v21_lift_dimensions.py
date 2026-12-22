import json
import os
import unittest
from itertools import combinations, product
from pathlib import Path

from scripts.v21_lift_dimensions import continuous, joint_partition, minimal_hitting_sets, support_histories


class JointPartitions(unittest.TestCase):
    def test_every_truth_table_on_three_binary_dimensions(self):
        rows = list(product((0, 1), repeat=3))
        for flags in product((False, True), repeat=8):
            keys = []
            for n in range(4):
                for key in combinations(range(3), n):
                    if any(set(s).issubset(key) for s in keys):
                        continue
                    labels = {}
                    for r, v in zip(rows, flags, strict=True):
                        features = tuple(r[i] for i in key)
                        if v != labels.setdefault(features, v):
                            break
                    else:
                        keys.append(list(key))
            self.assertEqual(minimal_hitting_sets(rows, flags), sorted(keys))
        self.assertEqual(minimal_hitting_sets(rows * 2, [True] * 8 + [False] * 8), [])

    def test_history_stops_at_undo_reset_resize_and_game_boundary(self):
        raw = dict(game_id="g", levels_completed=0, guid="x", frame=[[[1]]], state="NOT_FINISHED")
        action = dict(action=dict(id=2))
        self.assertTrue(continuous(action, raw, raw))
        for verb in (0, 7):
            self.assertFalse(continuous(dict(action=dict(id=verb)), raw, raw))
        for change in (dict(levels_completed=1), dict(guid="y"), dict(frame=[[[1, 2]], [[1]]])):
            self.assertFalse(continuous(action, raw, dict(raw, **change)))

    def test_actual_sources_are_prior_to_dispatch(self):
        from tests.bench.v14_policy_evidence import observable_successor
        rows = {}
        for i, a in enumerate([0, 7, 2, 3, 4, 1]):
            raw = dict(game_id="g", levels_completed=0, guid="x", frame=[[[i]]],
                       available_actions=[1, 2, 3, 4, 7], state="NOT_FINISHED")
            event = dict(sequence=i, action=dict(id=a), before_ref=str(i-1) if i else None)
            rows[str(i)] = event, raw
        observation = observable_successor(rows["2"][1])
        c = dict(versions={"3": "3"}, before=observation["frame"], history=[2],
                 source_shape=observation["shape"], source_actions=observation["actions"],
                 successors=[observable_successor(rows["3"][1])])

        def read():
            return support_histories([c], [3, -1, -1], rows.__getitem__, "4", rows["4"][1])
        self.assertEqual(read(), dict(sources=[[dict(event="3", before="2", history=[2])]],
                                     current_history=[2, 3, 4], reads=["1", "2", "3", "4"]))
        c["versions"]["5"] = "5"
        with self.assertRaisesRegex(ValueError, "Future"):
            read()

    @unittest.skipUnless(os.environ.get("TDDE_LIFT_DIMENSIONS"), "Julia joint dimension packet")
    def test_julia_bindings_all_minimal_tests_and_failures(self):
        p = json.loads(Path(os.environ["TDDE_LIFT_DIMENSIONS"]).read_text())
        for field, rows, support in (("packet", "rows", p["support"]), ("missing", "rows", None),
                                     ("moved", "anchors", None)):
            expected = joint_partition(p[rows], p["flags"], p["direct"], support)
            self.assertEqual(p[field], expected)
        p["support"]["sources"][1].append(p["support"]["sources"][0][0])
        conflict = joint_partition(p["rows"], p["flags"], p["direct"], p["support"])
        self.assertEqual(conflict["status"], "missing_dimension")
        self.assertIsNone(conflict["feature"])

    @unittest.skipUnless(os.environ.get("TDDE_LIFT_PAIRED"), "Julia paired query packet")
    def test_paired_query_and_data_substitutions(self):
        from copy import deepcopy
        from scripts.v21_lift_dimensions import checked_lift_comparisons

        p = json.loads(Path(os.environ["TDDE_LIFT_PAIRED"]).read_text())
        prior = dict(frame=[[[1] * 4] * 3], game_id="g", levels_completed=0, available_actions=[1, 4, 6])

        def validate(record):
            checked_lift_comparisons(
                {"lift_comparisons": [record]}, {"event_reads": ["src"]}, {"before_ref": "paid", "sequence": 3},
                prior, lambda ref: ({"sequence": 2}, prior), lambda ref: {"abstraction_feedback": p["prior"]})

        validate(p["record"])
        for k, key, value in (("with_read", "indices", []), ("without_read", "indices", [1]),
                              ("live", "first", None), ("with_read", "rank", 0)):
            changed = deepcopy(p["record"])
            changed[k][key] = value
            with self.assertRaises(ValueError):
                validate(changed)
        for target in ("columns", "joint", "before", "pixels"):
            changed = deepcopy(p["record"])
            changed[target] = []
            with self.assertRaises(ValueError):
                validate(changed)
