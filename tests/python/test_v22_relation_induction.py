"""Unit tests on finite diagrams. No game simulation or hidden state."""
import ast
from collections import Counter
from pathlib import Path
import unittest

import numpy as np

from tests.bench import v22_relation_induction as rules
from tests.bench import v22_relation_replay as replay
from tests.bench import v22_partial_relations as partial


def edges(*pairs):
    return tuple(((left,), (right,)) for left, right in pairs)


class RelationTests(unittest.TestCase):
    def test_no_game_specific_arithmetic(self):
        for module in [rules, partial]:
            tree = ast.parse(Path(module.__file__).read_text())
            # Outside the solver pathlib uses / for joining filenames.
            self.assertFalse(any(isinstance(node, (ast.Mod, ast.FloorDiv)) for node in ast.walk(tree)))
            for item in tree.body:
                if module is rules or getattr(item, "name", "") in ("ask", "complete", "exercised", "informative"):
                    self.assertFalse(any(isinstance(node, ast.Div) for node in ast.walk(item)))
            imports = [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
            self.assertFalse(any("transport" in name or "review" in name for name in imports))

    def test_one_source_is_insufficient(self):
        result = rules.extend(edges((6, 9), (6, 9)), (12,), lambda point: True)
        self.assertEqual(result.status, "insufficient")
        self.assertIsNone(result.answer)

    def test_mismatched_types(self):
        with self.assertRaises(ValueError):
            rules.subtract((1,), (2, 4))

    def test_equal_input_conflict(self):
        self.assertEqual(rules.infer(edges((3, 7), (3, 9)), (5,)).status, "conflicting_inputs")

    def test_ranker_may_not_break_ties(self):
        proposal = rules.Program("result-source", ((-2,), (2,)), "result", (6,), 2)
        self.assertIsNone(proposal.execute((3,)))

    def test_reflection_has_unseen_displacement(self):
        result = rules.infer(edges((1, 9), (4, 6), (5, 5)), (3,))
        self.assertEqual(result.prediction, (7,))

    def test_relabel_and_reorder(self):
        def graph(start, unit):
            observed = edges((start, start + 4 * unit), (start + unit, start))
            point = (start + 4 * unit,)
            allowed = lambda location: abs(location[0]) < 1000
            first = rules.extend(observed, point, allowed)
            self.assertEqual(first, rules.extend(observed[::-1] + observed, point, allowed))
            self.assertEqual(first.answer, (start + 3 * unit,))
            self.assertEqual(len(set(first.graphs)), 1)
            self.assertEqual(len(first.graphs[0]), 5)
        graph(2, 3)
        graph(-41, 8)
        graph(8, -6)

    def test_no_witness_allows_fresh_symbol(self):
        result = partial.complete(edges((1, 3), (3, 1)), (2,), [])
        self.assertEqual(len(result["feasible"]), 4)
        self.assertIsNone(result["answer"])

    def test_observed_not_missing(self):
        with self.assertRaises(ValueError):
            partial.complete(edges((2, 8)), (2,), [])

    def test_witnesses_require_distinct_starts(self):
        self.assertFalse(rules.equations(edges((5, 7)), edges((7, 5))))

    def test_paths_force_edge(self):
        left = edges((1, 3), (2, 1))
        right = edges((1, 2), (3, 1), (6, 4))
        laws = rules.equations(left, right)
        implied = partial.complete(left, (4,), [(right, laws)])
        self.assertEqual(implied["answer"], (6,))
        self.assertEqual(partial.complete(left, (4,), [])["answer"], None)

    def test_identity_only_support_has_no_effect(self):
        first = edges((2, 2), (4, 4), (9, 10))
        second = edges((2, 2), (4, 4), (1, 8))
        laws = rules.equations(first, second)
        self.assertTrue(laws)
        self.assertEqual(partial.informative(first, [(second, laws)]), [])

    def test_mask_is_rebuilt(self):
        record = replay.Record()
        for when, (left, right) in enumerate(edges((3, 9), (5, 3), (7, 5)), 1):
            record.observe((left[0], 0), (right[0], 0), when)
        decision = replay.propose(record, (7, 0), bytes([0, 0]))
        self.assertNotIn(3, decision["masked"]["sources"])
        self.assertTrue(all(start != (7, 0) for start, end in decision["masked"]["edges"]))

    def test_action_coordinates_and_isolation(self):
        prior = {"available_actions": [6, 7]}
        self.assertEqual(replay.validate_command(prior, (6, 21, 19))["data"], {"x":21, "y":19})
        with self.assertRaises(ValueError):
            replay.validate_command(prior, (6, 64, 0))
        self.assertEqual(replay.plan({}, b"", (7, -1, -1)), {})

    def test_ordered_edits(self):
        original = np.zeros((64, 64), dtype=np.uint8)
        altered = original.copy()
        altered[2, 3] = 9
        stats = Counter()
        result = replay.verify_diff(original.tobytes(), [altered, original], stats)
        self.assertEqual(result, original.tobytes())
        self.assertEqual((stats["net"], stats["edits"], stats["restored"]), (0, 2, 1))


if __name__ == "__main__":
    unittest.main()
