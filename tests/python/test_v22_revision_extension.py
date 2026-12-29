"""Independent extension may consume a matching question but cannot reopen the official score."""
from unittest import TestCase
from tests.bench.v22_revision_extension import candidates, obligation, comparison


class Extension(TestCase):
    def setUp(self):
        self.item = dict(id="matched", method="m", purpose="aggregate", generation=2, members=[1],
                         expected=6, inputs=[8, 42, 2])
        self.menu = [dict(command=[n, -1, -1], calls=[self.item] if n != 1 else []) for n in range(1, 4)]

    def test_every_match_is_planned_in_menu_order_before_seeing_any_outcome(self):
        self.assertEqual(candidates(self.menu, "matched", [3, 2, 1]), self.menu[1:])
        for bad in (self.menu[:-1], self.menu+[self.menu[0]], self.menu[::-1],
                    [*self.menu[:2], dict(self.menu[-1], calls=[self.item, self.item])]):
            with self.assertRaises(ValueError):
                candidates(bad, "matched", [1, 2, 3])

    def test_unpaid_source_or_cluster_never_becomes_a_measured_trial(self):
        source = dict(events=["a"], groups=["g"], teaching=["s"])
        check = dict(status="settled", values=dict(totals=[3]))
        self.assertEqual(obligation(self.item, source, check, "later", "later"), ("refuted", 3))
        for event, group in (("a", "b"), ("b", "g"), ("s", "b"), ("b", "s"), ("b", None)):
            self.assertEqual(obligation(self.item, source, check, event, group), ("unknown", None))
        self.assertEqual(obligation(self.item, source, dict(check, status="partial"), "t", "t"),
                         ("unknown", None))

    def test_comparison_does_not_use_an_unpaid_measurement_or_prefer_a_success(self):
        baseline = {"direct": 5, "bounded": 3, "none": None}
        self.assertEqual(comparison(6, None, baseline), {"absolute": None, "avoided": {}})
        self.assertEqual(comparison(6, 1, baseline), {"absolute": 5, "avoided": {"direct": -1, "bounded": -3}})

    def test_endpoint_side_effects_do_not_imply_a_hold_obligation(self):
        from tests.bench.v22_revision_extension import scope
        before = [[3, 3, 3, 3]]
        data = dict(frame=[[[4, 3, 4, 4]], [[4, 4, 3, 4]]])
        cache = dict(rows=[dict(id="a", sites=[1, 2], prior=3, value=4, status="known"),
                           dict(id="b", sites=[3, 4], prior=3, value=None, status="unresolved")])
        self.assertEqual(scope(before, data, cache), dict(groups=[dict(id="a", n=2, hits=2, complete=True)],
                         requested=2, complete=1, errors=1, outside=1, visits=3, transient=1, explicitly_protected=0))

    def test_both_commands_are_evaluated_against_the_same_group(self):
        from tests.bench.v22_revision_extension import common_scope
        before = [[2, 2, 3]]
        cluster = dict(id="pair", prior=2, value=7, sites=[1, 2], status="known")
        plans = [dict(action=dict(id=2), generated_reads=dict(rows=[])),
                 dict(action=dict(id=5), generated_reads=dict(rows=[cluster]))]
        records = [dict(answer=dict(frame=[[[2, 7, 4]]])), dict(answer=dict(frame=[[[7, 7, 3]]]))]
        report = common_scope(before, plans, records)
        self.assertEqual(report["endpoint_difference"], [dict(left=0, right=1, sites=2)])
        self.assertEqual(len(report["queries"]), 1)
        row, = report["queries"]
        self.assertEqual(row["owner"], 1)
        self.assertEqual([r["complete"] for r in row["answers"]], [0, 1])
        self.assertEqual([r["outside"] for r in row["answers"]], [1, 0])

    def test_one_new_port_must_explain_actual_old_collision(self):
        from tests.bench.v22_revision_extension import correction
        old = dict(ports=[1], rows=[[8, 2, 1], [8, 3, 1]], target=[3, 2], events=["a", "b"])
        new = dict(ports=[1, 2], rows=old["rows"]+[[8, 2, 4]], target=[3, 2, 5], events=["a", "b", "x"])
        parent = dict(expected=3, actual=5)
        report = correction(old, new, parent, "x")
        self.assertEqual(report["old_aliases"], ["a"])
        self.assertEqual(report["extra"], [2])
        for bad in (dict(new, ports=[1]), dict(new, rows=old["rows"]+[[8, 2, 1]]),
                    dict(new, target=[3, 2, 3]), dict(new, events=["a", "b", "y"])):
            with self.assertRaises(ValueError):
                correction(old, bad, parent, "x")
