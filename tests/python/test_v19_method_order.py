"""Independent enumeration-order comparisons on finite task tables."""

from copy import deepcopy
import unittest

from scripts.v19_method_order import checked_method_order, replay_order
from tests.bench.v14_computation_process import canonical


class TransferOrderTests(unittest.TestCase):
    def setUp(self):
        def window(cohort, event, menu):
            problem = dict(cohort=cohort, needs=[dict(action=dict(id=i)) for i in (1, 2, 3)],
                           strategies=[dict(event=event, menu=menu, group=event)])
            status, paths, executions, work = replay_order(problem, {})
            audit = dict(definition="method", status=status, paths=paths, executions=executions, work=work)
            return dict(phase="settled", id=cohort, preservation_problems=[problem],
                        discovery=dict(learning="generated", methods=[dict(cohort=cohort, audit=audit)]))

        self.previous = dict(**window("first", "a", [2, 3]), end_step=1)
        self.current = dict(**window("next", "b", [1, 2]), start_step=2)
        task = self.current["preservation_problems"][0]
        choices = dict(quantifier="all", recovery="requirement")
        status, paths, executions, work = replay_order(task, choices)
        witnesses = [dict(cohort="first", events=["a"], field=k, accepted=4, rejected=i, preferred=v)
                     for (k, v), i in zip(choices.items(), [2, 3])]
        material = dict(version=1, method="method", window="first", witnesses=witnesses)
        order = dict(status="generated", definition=canonical(material), material=material)
        self.rewrite = dict(status=status, paths=paths, executions=executions, work=work,
                            same_result=True, order=order, elapsed_ns=1)
        self.current["discovery"]["methods"][0]["audit"]["rewrite"] = self.rewrite

    def test_unseen_task_and_unmodified_baseline(self):
        checked_method_order(self.previous, self.current)
        self.assertEqual(len(self.rewrite["paths"]), 1)
        self.assertEqual(len(self.current["discovery"]["methods"][0]["audit"]["paths"]), 4)
        for field, val in (("work", 0), ("paths", []), ("same_result", False)):
            original = self.rewrite[field]
            self.rewrite[field] = val
            with self.subTest(field), self.assertRaises(ValueError):
                checked_method_order(self.previous, self.current)
            self.rewrite[field] = original

    def test_repeated_group_and_overlapping_windows(self):
        for field in ("group", "event"):
            prior = deepcopy(self.previous)
            prior["preservation_problems"][0]["strategies"][0][field] = "b"
            with self.subTest(field), self.assertRaises(ValueError):
                checked_method_order(prior, self.current)
        self.previous["end_step"] += 1
        with self.assertRaises(ValueError):
            checked_method_order(self.previous, self.current)

    def test_rejected_program_cannot_be_invented(self):
        self.previous["discovery"]["methods"][0]["audit"]["paths"][1]["accepted"] = True
        with self.assertRaises(ValueError):
            checked_method_order(self.previous, self.current)
