from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from scripts import v22_search_methods as methods
from scripts import v22_unified_search as search


class MethodReview(TestCase):
    def test_full_irredundant_antichain_and_ties(self):
        clauses = [dict(fields=[1, 2]), dict(fields=[1, 3])]
        # A shortest-only comparison would lose the second generator.
        self.assertEqual(methods.bases(clauses, 3), [[1], [2, 3]])
        self.assertRaises(ValueError, methods.bases, [dict(fields=[])], 3)
        raw = [((1, 2, 4),), ((1, 3, 4),), ((3, 3, 5),)]
        kept = methods.compact(clauses, [[1, 2], [1, 3]], raw, 3, "paid")
        self.assertEqual(kept, [dict(fields=[1, 3]), dict(fields=[2], event="paid", witness=[1, 2])])
        self.assertEqual(methods.compact(kept, [[1, 2]], raw, 3, "new"), kept)
        self.assertRaises(ValueError, methods.compact, [], [[1, 1]], raw, 3, "bad")

    def test_issue_cannot_be_its_own_evidence(self):
        issue = dict(mode="full", catalog="catalog", build="build", seal="s", reads=["a", "b"], prefix="b",
                     plans=[dict(fields=[])], method=None)
        root = dict(role=dict(arity=3), origin=dict(origin="c", problem="p"), occurrence="o")
        blocks = ([1, 1], [((1, 2, 3),), ((1, 2, 4),)], [1, 1], [], [])
        state = dict(revisions=1, history="first", clauses=[dict(fields=[1, 2, 3], event="b", witness=[1, 2])])
        plans = [dict(fields=[3])]
        step = lambda s: methods.reconstruct(s, issue, root, dict(trigger="failure"), plans, [1, 2], [], blocks)
        first = step(state)
        self.assertTrue(first["solved"])
        self.assertFalse(first["tested"] or first["next"]["enabled"])
        issue["method"] = first["next"]
        self.assertRaises(ValueError, step, first)
        issue.update(prefix="c", reads=["a", "b", "c"])
        root["origin"]["origin"] = "d"
        recheck = step(first)
        self.assertTrue(recheck["gain"] and recheck["next"]["enabled"])
        self.assertFalse(recheck["applied"])
        self.assertEqual(recheck["next"]["confirmed"], "d")
        root["origin"]["origin"] = "e"
        issue.update(method=recheck["next"], prefix="d", reads=["a", "b", "c", "d"])
        self.assertTrue(step(recheck)["applied"])
        for mode in ("no_failure", "no_discovery", "no_retention"):
            issue["mode"] = mode
            self.assertRaises(ValueError, step, recheck)
        issue["mode"] = "shadow"
        self.assertFalse(step(recheck)["applied"])
        issue["mode"] = "full"
        forged = deepcopy(recheck)
        forged["next"]["enabled"] = False
        self.assertRaises(ValueError, step, forged)
        blocks[1][1] = ((2, 2, 3),)
        failure = methods.reconstruct(recheck, issue, root, dict(trigger="failure"), [dict(fields=[1])],
                                      [1, 2], [], blocks)
        self.assertEqual(failure["withdrawn"], recheck["next"]["id"])
        self.assertFalse(failure["next"]["enabled"] or failure["applied"])
        self.assertEqual(failure["next"]["fields"], [1, 3])

    def test_v2_needs_both_charges_and_build(self):
        usage = dict(elapsed_ns=4, compile_ns=0, allocated=10)
        old = {k: usage for k in search.LEGACY_COSTS}
        self.assertRaises(ValueError, search.cost_summary, old)
        self.assertEqual(search.cost_summary(old, 1)["added_ns"], 24)
        row = dict(unified_search_mode="full", unified_search_build="b", unified_search_version=2)
        with patch.object(search, "supplied", return_value=2):
            self.assertEqual(search.declaration("commit", row, "b"), "full")
            self.assertRaises(ValueError, search.declaration, "commit", dict(row, unified_search_version=1), "b")
        with patch.object(search, "supplied", return_value=1):
            self.assertRaises(ValueError, search.declaration, "commit", row, "b")
