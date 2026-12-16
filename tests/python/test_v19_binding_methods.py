"""Independent checks of the typed binding constructor and its ancestry."""
from copy import deepcopy
import unittest

from scripts.v19_binding_methods import BindingReplay, minimal_keys
from tests.bench.v14_program_process import CoverageHistory, public_context


class BindingMethods(unittest.TestCase):
    def setUp(self):
        self.reader = BindingReplay()
        self.groups = {}
        self.coverage = CoverageHistory()
        self.scope = dict(width=1, receipts=False)

    def study(self, i, same=False):
        g = self.groups
        ref = f"e{i}"
        g[ref] = f"g{i}"
        old = dict(id=3, point=[-1, -1], context=f"old{i}")
        new = old if same else dict(old, context=f"new{i}")
        self.reader.pending = dict(event=ref, refs=[f"e{i-1}", ref], fact=old, probes=[old, new], usable=True)
        return self.reader.expected(self.coverage, g, "origin", self.scope)

    def test_provenance_retention_and_counterexample(self):
        rows = [self.study(i, i == 8) for i in range(1, 10)]
        self.assertEqual(rows[0]["trials"][0]["status"], "missing_origin")
        self.assertEqual(rows[2]["trials"][0]["steps"][0]["status"], "shared_ancestor")
        self.assertEqual(rows[7]["trials"][0]["steps"][0]["status"], "retained_only")
        self.assertFalse(any(r["scope"] for r in rows))
        certified = self.study(10)
        self.assertTrue(certified["scope"])
        self.assertEqual(certified["epochs"][0]["sources"], ["e2", "e4", "e6", "e10"])
        self.reader.pending = None
        changed = self.reader.expected(self.coverage, self.groups, "origin", self.scope, {"e3"})
        self.assertFalse(changed["scope"])
        self.assertEqual(changed["withdrawals"][0]["reason"], dict(causes=["e3"]))

    def test_new_parameter_is_not_licensed_by_a_frame_match(self):
        for i in range(1, 9):
            self.study(i)
        fact = dict(id=6, point=[1, 1], context="cell")
        self.groups.update(p="x", q="y")
        trial = dict(usable=True, refs=["p", "q"], event="q", fact=fact, probes=[fact, fact, dict(fact, point=[2, 1])])
        self.reader.pending = trial
        row = self.reader.expected(self.coverage, self.groups, "cell", self.scope)
        self.assertTrue(row["scope"])
        self.assertFalse(row["parameters"])
        self.assertEqual(row["epochs"][1]["status"], "induction")
        self.assertEqual(minimal_keys([{"context", "point"}])["status"], "needs_distinction")
        self.assertEqual(minimal_keys([set()])["status"], "unobservable")
        self.assertEqual(minimal_keys([{"context"}, {"point"}])["solutions"][0]["fields"], ["context", "point"])

    def test_omitted_obligation_or_changed_program_is_rejected(self):
        for i in range(1, 8):
            self.study(i)
        prefix = deepcopy(self.reader)
        expected = self.study(8)
        prefix.pending = self.reader.pending
        obs = dict(state="NOT_FINISHED", levels_completed=0, frame=[[[0]]], available_actions=[3])
        event = dict(action=dict(id=3), event_id="e9", before_ref="e8")
        decision = dict(context_coverage=dict(context=public_context(obs), previous=[]), binding_method=expected)
        deepcopy(prefix).verify(self.coverage, self.groups, self.scope, decision, obs, event, obs)
        for key in ("epochs", "trials", "consumer"):
            d = deepcopy(decision)
            del d["binding_method"][key]
            with self.assertRaises(ValueError):
                deepcopy(prefix).verify(self.coverage, self.groups, self.scope, d, obs, event, obs)

    def test_point_only_is_consumed_in_its_own_exact_cell(self):
        old = BindingReplay(version=1)
        self.coverage.rows["old"] = (None, [6, 2, 3], None)
        self.coverage.rows["other"] = (None, [1, -1, -1], None)
        self.coverage.contexts["same"].extend(["old", "other"])
        for i in range(4):
            sources = [f"p{2*i}", f"p{2*i+1}"]
            self.groups.update({s: s for s in sources})
            fact = dict(id=6, point=[i, 2], context="same")
            self.reader.pending = old.pending = dict(event=sources[-1], refs=sources, usable=True,
                fact=fact, probes=[fact, fact, dict(fact, point=[i, 3])])
            current = self.reader.expected(self.coverage, self.groups, "same", self.scope)
            previous = old.expected(self.coverage, self.groups, "same", self.scope)
        self.assertEqual(current["epochs"], previous["epochs"])
        self.assertIsNone(previous["consumer"])
        self.assertEqual(current["consumer"], "frontier_coverage")
        self.assertEqual(current["matches"], [dict(key=[6, 2, 3], events=["old"])])
        self.reader.pending = None
        self.assertFalse(self.reader.expected(self.coverage, self.groups, "other", self.scope)["matches"])
