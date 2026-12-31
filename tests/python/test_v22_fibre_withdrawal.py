"""The ancestor can disappear before the teacher which used its obstruction."""
import unittest

from scripts.v22_generated_methods import MethodReview
from scripts.v22_revision_study import withdrawn_copy


def scenario():
    ledger = MethodReview(8)
    ledger.library.methods.update({
        "root": dict(parent=None, definition="logic", arity=2),
        "same": dict(parent=None, definition="logic", arity=2),
        "child": dict(parent="same", definition="nested", arity=3),
        "unrelated": dict(parent=None, definition="else", arity=1),
    })
    pending = ledger.library.delayed
    pending.parents.update(gap="child", safe="unrelated", expired="root")
    ledger.active["literal"] = dict(method=None, dependencies=["gap"], events=["prior"], sensors=[1])
    ledger.active["independent"] = dict(method=None, dependencies=["safe"], events=["prior"], sensors=[2])
    f = ledger.fibre
    f.verified["literal", 2] = "first", "prior", 2
    f.verified["independent", 1] = "second", "prior", 3
    f.pool = [dict(roots=["gap", "demo"]), dict(roots=["safe", "new"])]
    f.dependencies = {"gap", "demo", "second"}
    f.root = dict(id="learned")
    f.models[(1,)] = dict(id="specialized")
    f.terms.update(learned=f.root, specialized=f.models[(1,)])
    f.grants[(1,)].add("grant")
    f.samples[(1,)] = ["point"]
    f.support[(1,)].add("support")
    f.certificates.append(dict(source="specialized"))
    f.seed, f.teachers = ["problem"], f.pool.copy()
    ledger.selection.history["anchor", (1, -1, -1), "learned", (1,), "reuse"].append(dict(event="lesson"))
    ledger.selection.last = "before"
    ledger.selection.sequence = 8
    return ledger


class FibreWithdrawal(unittest.TestCase):
    def test_retire_current_specializations_and_preserve_unrelated_examples(self):
        original = scenario()
        cut, roots = withdrawn_copy(original, "root")
        self.assertEqual(roots, ["root", "same"])
        self.assertEqual(set(cut.library.methods), {"unrelated"})
        self.assertEqual(set(cut.active), {"independent"})
        self.assertIsNone(cut.fibre.root)
        self.assertEqual(cut.fibre.pool, [dict(roots=["safe", "new"])])
        self.assertEqual(set(cut.fibre.verified), {("independent", 1)})
        for field in ("models", "terms", "samples", "support", "grants", "certificates"):
            self.assertFalse(getattr(cut.fibre, field), field)
        self.assertFalse(cut.selection.history)
        self.assertEqual((cut.selection.last, cut.selection.sequence), ("before", 8))
        self.assertEqual(original.fibre.root, dict(id="learned"))
        self.assertEqual(len(original.fibre.verified), 2)
        self.assertEqual(len(original.fibre.pool), 2)
        self.assertTrue(original.fibre.grants)
        self.assertTrue(original.selection.history)

    def test_independent_root_and_its_revision_survive(self):
        ledger = scenario()
        cut, _ = withdrawn_copy(ledger, "unrelated")
        self.assertEqual(cut.fibre.root, ledger.fibre.root)
        self.assertEqual(cut.fibre.models, ledger.fibre.models)
        self.assertEqual(cut.fibre.grants, ledger.fibre.grants)
        self.assertEqual(cut.selection.history, ledger.selection.history)
        self.assertEqual(cut.fibre.pool, [dict(roots=["gap", "demo"])])
        self.assertEqual(set(cut.fibre.verified), {("literal", 2)})

    def test_gap_outlives_the_reader_but_does_not_retain_pixels(self):
        ledger = scenario()
        ledger.active.clear()
        # An installed source may rely on an example no longer in the queue.
        ledger.fibre.pool = [dict(roots=["safe"])]
        pending = ledger.library.delayed
        pending.history["demo"] = 2, bytes([0, 1])
        pending.close(ledger.active, "after", True, needed=ledger.fibre.references())
        self.assertEqual(pending.parents, {"gap": "child", "safe": "unrelated"})
        self.assertFalse(pending.history)
        cut, _ = withdrawn_copy(ledger, "root")
        self.assertIsNone(cut.fibre.root)
        self.assertEqual(cut.fibre.pool, [dict(roots=["safe"])])
        pending.close({}, "next", True)
        self.assertFalse(pending.parents)

    def test_waiting_examples_also_depend_on_ancestors(self):
        ledger = scenario()
        ledger.fibre.root = None
        cut, _ = withdrawn_copy(ledger, "root")
        self.assertEqual(cut.fibre.pool, [dict(roots=["safe", "new"])])
        self.assertNotIn(("literal", 2), cut.fibre.verified)

    def test_application_keeps_the_failing_sensor_column(self):
        from scripts.v22_fibre_runtime import normalized
        ledger = MethodReview(8)
        t = dict(rows=[[3, 8, 4], [3, 8, 7], [3, 9, 7]], sensors=[1], target=[1, 0, 1],
                 failure=dict(ports=[2]), events=["a", "b", "c"])
        for name, value in zip(t["events"], (4, 7, 7), strict=True):
            ledger.library.delayed.history[name] = 1, bytes([value])
        # A new teaching probe sees the base roles only. The prior conflict
        # was on the learned extra sensor, so its own reader keeps that port.
        self.assertEqual(normalized(t)["rows"], [[3, 8], [3, 8], [3, 9]])
        p = ledger.fibre.problem(ledger, t, bytes([6]))
        self.assertEqual([value for graph, value in p], [0, 1])
        self.assertEqual([x[0] for x in p[0][0].frames], [7, 4, 7, 6])
        self.assertEqual([x[0] for x in p[1][0].frames], [7, 4, 7, 6])
        bad = dict(t, rows=[[3, 8, 9], *t["rows"][1:]])
        with self.assertRaisesRegex(ValueError, "sensor"):
            ledger.fibre.problem(ledger, bad, bytes([6]))
        for sites in ([0], [2], [True], [1, 1]):
            with self.assertRaisesRegex(ValueError, "sensor"):
                ledger.fibre.problem(ledger, dict(t, sensors=sites), bytes([6]))
        t["failure"]["ports"] = [1]
        with self.assertRaises(ValueError):
            ledger.fibre.problem(ledger, t, bytes([6]))
        t["failure"]["ports"] = [3]
        with self.assertRaises(ValueError):
            ledger.fibre.problem(ledger, t, bytes([6]))
