"""Finite projections and multiplicity arithmetic only."""

import unittest
from itertools import product

from scripts.v18_numeric_consumers import declared_totals, guard_totals, scalar_totals


class ConsumerAccounting(unittest.TestCase):
    def test_same_program_and_group_are_not_new_experiments(self):
        for path, outside in product(("joint_cover", "singleton"), (True, False, None)):
            term = dict(path=path, status="refuted", queries=3, syntax=0, group=1, outside=outside,
                        selected_queries=[], accompanying=[0, 1, 2], action_inputs=[])
            counts = guard_totals([term, term, dict(term, status="unread", accompanying=[])])[path]
            self.assertEqual((counts["queries"], counts["measured"], counts["syntax"]), (9, 2, 1))
            self.assertEqual(counts["outcomes"], dict(refuted=2, unread=1))
            self.assertEqual((counts["selected"], counts["accompanying"], counts["action_inputs"]), (0, 2, 0))
            self.assertEqual(counts["outside_groups"], int(outside is True))
            self.assertEqual(counts["unknown_origin"], 2 if outside is None else 0)

    def test_aggregation_preserves_cold_scopes_and_missing_values(self):
        self.assertIsNone(declared_totals([]))
        self.assertIsNone(scalar_totals([]))
        inputs = dict(declarations=6, skipped=1, scopes=2, scoped_programs=3, input_classes=2,
                      missing_classes=1, scoped_guards=4)
        totals = declared_totals([inputs]*2)
        self.assertEqual(totals, dict(decisions=2, **{k: v*2 for k, v in inputs.items()}))
        self.assertNotIn("hits", totals)
        task = dict(requests=4, hits=1, evaluations=3, bypassed=1, bound_requests=2, bound_hits=1,
                    paired_bound_hits=0, declared_queries=5, projection_ns=3, evaluation_ns=8,
                    maintenance_ns=1, wall_ns=12)
        measured = scalar_totals([task, task, dict.fromkeys(task, 0)])
        self.assertEqual(measured, dict(rankings=3, nonempty=2, **{k: v*2 for k, v in task.items()}))
