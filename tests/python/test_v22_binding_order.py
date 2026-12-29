"""Conditional controls for choosing a slot when an original learned reader has no answer."""
from collections import Counter
from unittest import TestCase

from scripts.v22_generated_methods import table
from tests.bench.v22_binding_order import alternatives, references, compare_fill, resolve


def subject(name, rows, target, ports, keep=()):
    return dict(id=name, method="m", rows=rows, target=target, ports=ports,
                failure=dict(ports=keep), search=dict(site=0), reference=table(rows, target, ports))


class BindingOrderTests(TestCase):
    def test_retry_and_simple_baselines_have_identical_population(self):
        missing = {"later": (0, "R", [2])}
        both = {"live": (1, "R", [1]), **missing}
        image = [[3, 4]]
        predictions = references({("terminal", 3, 1): missing, ("reuse", 4, 1): missing,
                                  ("reuse", 4, 2): both, ("protection", 4, 2): {}}, image)
        self.assertEqual(predictions, {("terminal", 3, 1): (0, 3, 3), ("reuse", 4, 1): (0, 0, 1)})
        scores = Counter()
        compare_fill(scores, predictions["terminal", 3, 1], 3)
        compare_fill(scores, predictions["reuse", 4, 1], 0)
        compare_fill(scores, predictions["reuse", 4, 1], None)
        self.assertEqual((scores["eligible"], scores["unknown"]), (3, 1))
        self.assertEqual((scores["later_supported"], scores["still_supported"], scores["retain_supported"]), (1, 2, 1))
        self.assertEqual((scores["retain_regression"], scores["retain_recovery"]), (1, 1))

    def test_direct_local_search_recovers_specific_projection_after_first_miss(self):
        row = subject("R", [[3, 1, 3, 6], [3, 1, 3, 1], [3, 5, 4, 1]], [3, 4, 3], [3, 2], [3])
        work = Counter()
        packet = alternatives(row, work)
        self.assertEqual([ports for ports, _ in packet], [[3, 1], [3, 2]])
        outputs = resolve([(row, [3, 7, 4, 1], packet)], work)
        self.assertNotIn("first", outputs)
        for kind in ("live", "same_owner", "eager", "later", "agreed"):
            self.assertEqual(outputs[kind], (3, "R", [3, 2]))
        self.assertEqual((work["first_reads"], work["later_reads"], work["eager_reads"]), (1, 2, 2))
        for _ in range(2):
            resolve([(row, [3, 5, 4, 1], packet)], work)
        self.assertEqual((work["first_reads"], work["later_reads"], work["eager_reads"]), (3, 4, 4))

    def test_competing_direct_reader_cannot_preempt_the_only_existing_result_in_later_mode(self):
        old = subject("old", [[2, 5, 6], [2, 1, 7]], [1, 0], [1])
        fresh = subject("fresh", [[2, 7, 6], [2, 8, 7]], [0, 1], [1])
        query = [2, 7, 6]
        cost = Counter()
        result = resolve([(r, query, alternatives(r, cost)) for r in (old, fresh)], cost)
        self.assertEqual(result["eager"], (1, "old", [2]))
        self.assertNotIn("agreed", result)
        for k in ("first", "same_owner", "later", "live"):
            self.assertEqual(result[k], (0, "fresh", [1]))
        self.assertEqual(cost["later_reads"], 2)

    def test_no_missing_value_no_undocumented_column_or_lookup_outside_matched_key(self):
        row = subject("Q", [[3, 2, -1, 6], [3, 1, 7, 6]], [3, 4], [1])
        choices = alternatives(row, Counter())
        self.assertEqual([p for p, _ in choices], [[1]])
        self.assertFalse(resolve([(row, [0, 2, 7, 6], choices)], Counter()))
        with self.assertRaisesRegex(ValueError, "unrestorable"):
            alternatives(dict(row, ports=[3]), Counter())
