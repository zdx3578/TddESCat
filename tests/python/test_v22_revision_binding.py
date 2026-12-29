"""An induced rule must choose its own arguments before literal search."""
from pathlib import Path
from collections import Counter
from copy import deepcopy
import sys
import unittest

if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(ROOT/"python/src"), str(ROOT/"scripts"), str(ROOT)]

from scripts.v22_revision_binding import bind, learn, problem
from scripts.v22_generated_methods import MethodReview
from tests.python.test_v22_generated_methods import episode
from scripts.v22_revision_study import withdrawn_copy, independent_ablation
from tests.bench.v22_binding_controls import scan_cost
from tests.bench.v22_method_chains import History


def demonstration(n):
    rows = [[0, 5, 0, 5], [0, 7, 4, 7]]
    if n == 3:
        rows[1][1] = 5
        rows[1][2] = 0
    return dict(rows=rows, target=[0, 1], ports=[n], query=[0, 7, 0, 7], actual=1, failure=None)


class BindingTests(unittest.TestCase):
    def test_transfer_without_a_selected_projection_or_answer(self):
        a, b = demonstration(1), demonstration(3)
        rule = learn(a, b)
        challenge = problem([[0, 0, 4, 7, 1], [0, 3, 5, 7, 2]], [1, 2], [])
        self.assertEqual(set(challenge), {"old", "width", "rows", "conflicts", "retained"})
        self.assertEqual(challenge, problem(challenge["rows"], [66, -3], []))
        self.assertEqual(bind(rule, challenge)["ports"], [2])
        self.assertEqual(learn(b, a), rule)
        self.assertIsNone(bind(rule, problem([[0, 1], [0, 1]], [0, 1], [])))
        self.assertIsNone(bind(rule, problem([[0, -1], [0, 1]], [0, 1], [])))

    def test_anchors_are_hints_not_constants(self):
        a = demonstration(3)
        rule = learn(a, a)
        self.assertEqual(bind(rule, problem(a["rows"], a["target"], []))["probes"], 1)
        challenge = problem([[0, 3, 1, 0], [0, 3, 2, 0]], [1, 2], [])
        self.assertEqual(bind(rule, challenge)["ports"], [2])

    def test_multiple_distinctions_and_an_inherited_counterexample(self):
        rows = [[0, 1, 2], [0, 1, 3], [0, 2, 2]]
        a = dict(rows=rows, target=[0, 1, 1], ports=[1, 2], query=rows[1], actual=1, failure=None)
        rule = learn(a, a)
        self.assertEqual(bind(rule, problem(rows, a["target"], []))["ports"], [1, 2])
        old = dict(a, failure={"ports": [1]})
        revised = learn(old, old)
        self.assertNotEqual(rule, revised)
        self.assertIsNone(bind(revised, problem(rows, old["target"], [])))
        self.assertEqual(bind(revised, problem(rows, old["target"], [1]))["ports"], [1, 2])

    def test_visible_search_measurements_include_failure_and_skip_old_sites(self):
        a = demonstration(3)
        rule = learn(a, a)
        local = problem(a["rows"], a["target"], [])
        self.assertEqual(bind(rule, local, images=[])["site"], 0)
        q = problem([a["rows"][0]]*2, a["target"], [])
        pictures = [[2, 3, 4], [2, 7, 8]]
        work = Counter()
        self.assertEqual(bind(rule, q, images=pictures, meter=work)["site"], 2)
        self.assertEqual(bind(rule, q, images=pictures, meter=work, skip=[2])["site"], 3)
        self.assertIsNone(bind(rule, q, images=pictures, meter=work, skip=[2, 3]))
        self.assertEqual((work["attempts"], work["wide_attempts"], work["wide_columns"]), (3, 3, 5))
        raw = [[2, 3, 4], [2, 7, 4], [2, 3, 8]]
        request = dict(rows=[[0]]*3, target=[0, 1, 1], ports=[])
        scan_cost(raw, request, [2, 3], work)
        self.assertEqual(work["wide_columns"], 11)
        self.assertRaises(ValueError, scan_cost, raw, request, [3], Counter())

    def test_retired_gap_and_equivalent_method_are_removed(self):
        study = MethodReview(3)
        study.library.methods = {"p": dict(parent=None, arity=1, definition="root"),
                                 "a": dict(parent=None, arity=1, definition="alternative"),
                                 "c": dict(parent="p", arity=2, definition="child")}
        study.library.delayed.parents["old"] = "p"
        study.active = {"k": dict(method=None, dependencies=["old"]),
                        "d": dict(method="a", dependencies=[]), "other": dict(method=None, dependencies=["live"])}
        reduced, erased = withdrawn_copy(study, "c")
        self.assertEqual(erased, ["p"])
        self.assertEqual(set(reduced.active), {"d", "other"})
        reduced, erased = withdrawn_copy(study, "c", shape=True)
        self.assertEqual(erased, ["a", "p"])
        self.assertEqual(set(reduced.active), {"other"})
        self.assertEqual(len(study.active), 3)

    def test_irreversible_controls_never_teach_or_replace_real_proofs(self):
        audit = History(3)
        independent = MethodReview(3)
        for args, _ in episode():
            plan, paid = independent.simulate(*args)
            audit.observe(args, plan, paid)
        report = audit.report()
        self.assertEqual(report["counts"]["bound"], report["counts"]["generated"])
        self.assertEqual(audit.controls.concrete.library.methods, {})
        self.assertGreater(report["binding_controls"]["live_work"]["attempts"], 0)
        self.assertGreater(report["binding_controls"]["counts"]["concrete_obligations"], 0)

    def test_unknown_keys_leave_a_real_obligation_open(self):
        old, current = MethodReview(3), MethodReview(4)
        frame = [[0, 0, 0]]
        sample = [(1, [0, 0, 0]), (2, [1, 0, 0]), (1, [0, 0, 0]), (3, [0, 0, 0]),
                  (4, [1, 0, 0]), (1, [0, 1, 0]), (2, [0, 1, 0])]
        for i, (cmd, values) in enumerate(sample, 1):
            args = (i, str(i-1), str(i), str(i), [cmd, -1, -1], frame, [[values]], True)
            _, before = old.simulate(*args)
            plan, now = current.simulate(*args)
            if i == 5:
                self.assertEqual(len(before["conflicts"]), 0)
                self.assertEqual(len(now["conflicts"]), 1)
            if i == 7:
                self.assertEqual(len(plan["calls"]), 1)
                self.assertEqual(now["uses"][0]["status"], "refuted")
                correction = now["repairs"][0]
                self.assertEqual(correction["ports"], [1, 5])
                self.assertIsNone(correction["failure"]["parent"])
                self.assertEqual(correction["failure"]["event"], str(i))
            frame = [values]

    def test_replacement_is_one_vote_and_must_have_independent_ancestry(self):
        study = MethodReview(4)
        for n, c in ((1, 1), (2, 2)):
            study.simulate(n, str(n-1), str(n), str(n), [c, -1, -1], [[0]], [[[n-1]]], True)
        key = next(iter(study.active))
        original = study.active[key]
        study.active["later"] = dict(deepcopy(original), id="later", method=None, generation=0)
        original.update(method="first", generation=1)
        study.library.methods["first"] = dict(definition="definition", parent=None, arity=1)
        args = (3, "2", [2, -1, -1], [[0]])
        plan = study.forecast(*args)
        self.assertEqual((len(plan["calls"]), plan["skipped"]), (1, 1))
        shadow, removed = withdrawn_copy(study, "first")
        after = shadow.forecast(*args)
        self.assertEqual([x["id"] for x in after["calls"]], ["later"])
        record = dict(reader=key, child="first", disabled=removed, removed=1, retained=0, replacements=1,
                      before=plan["seal"], after=after["seal"])
        self.assertIsNotNone(independent_ablation(study, plan, record, 1, inputs=(args[-1],)))
        self.assertRaises(ValueError, independent_ablation, study, plan, dict(record, replacements=0),
                          1, inputs=(args[-1],))

    def test_real_invocation_rejects_changed_search(self):
        run = MethodReview(3)
        for args, _ in episode():
            p, q = run.simulate(*args)
            emitted = [r for r in q["repairs"] if r["method"]]
            if emitted:
                self.assertIn("search", emitted[0])
                break
        else:
            self.fail("no actual binding was issued")
        state = MethodReview(3)
        check = MethodReview(3)
        for args, _ in episode():
            p, q = state.simulate(*args)
            emitted = [r for r in q["repairs"] if r["method"]]
            if emitted:
                emitted[0]["search"]["probes"] += 1
                self.assertRaises(ValueError, check.verify, *args, p, q)
                break
            check.verify(*args, p, q)


if __name__ == "__main__":
    unittest.main()
