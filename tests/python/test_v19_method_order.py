"""Independent enumeration-order comparisons on finite task tables."""

from copy import deepcopy
import unittest

from scripts.v19_method_order import checked_method_order, replay_order
from tests.bench.v14_computation_process import canonical


class TransferOrderTests(unittest.TestCase):
    def test_finite_recovery_accepts_aliases_only_on_the_actual_rows(self):
        problem = dict(needs=[dict(action=dict(id=i)) for i in (1, 2)],
                       strategies=[dict(menu=[i], available=[i]) for i in (1, 2)])
        original = replay_order(problem, {})[1][-1]["program"]
        proposal = replay_order(problem, {}, version=3)[1][-1]["program"]
        self.assertEqual((original["right"], original["quantifier"]), (["menu"], "all"))
        self.assertEqual((proposal["right"], proposal["quantifier"]), (["available"], "any"))
        problem["strategies"][0]["available"] = [2]
        paths = replay_order(problem, {}, version=3)[1]
        self.assertEqual(paths[-1]["program"]["right"], ["menu"])
        self.assertFalse(any(p["accepted"] for p in paths if p["program"]["right"] == ["available"]))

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

    def test_primary_order_and_predecessors_cannot_be_substituted(self):
        for window in (self.previous, self.current):
            window["discovery"]["version"] = 2
            s = window["preservation_problems"][0]["strategies"][0]
            s.update(before="pre-"+s["event"], prior_group="ancestor-"+s["event"])
        audit = self.current["discovery"]["methods"][0]["audit"]
        self.rewrite["reference_paths"] = audit["paths"]
        audit.update(primary="learned_order", producer="learned_order",
                     **{k: self.rewrite[k] for k in ("paths", "status", "work", "executions", "elapsed_ns")})
        checked_method_order(self.previous, self.current)
        for change in (dict(primary="default_order"), dict(work=0), dict(paths=self.rewrite["reference_paths"])):
            bad = deepcopy(self.current)
            bad["discovery"]["methods"][0]["audit"].update(change)
            with self.assertRaises(ValueError):
                checked_method_order(self.previous, bad)
        for change in (dict(before=None), dict(prior_group="ancestor-a"), dict(before="a")):
            bad = deepcopy(self.current)
            bad["preservation_problems"][0]["strategies"][0].update(change)
            with self.assertRaises(ValueError):
                checked_method_order(self.previous, bad)
