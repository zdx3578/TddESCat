"""A visible map needs a witnessed conflict and a later independent admission."""
from copy import deepcopy
import unittest

from scripts.v22_visible_maps import VisibleMaps, independent_search


def tick(state, i, x, y, *, group=None, eligible=True, invalid=()):
    row = [100, 4225, x, 20, 21, 100, 4225]
    token = str(i)
    before = str(i-1)
    binding = ("anonymous", 1, 4)
    view = dict(key=binding, row=row, limits=[[0, 50]])
    offer = state.propose(view, i, invalid=invalid)
    receipt = state.settle(offer, view, token, before, token if group is None else group,
                           [y], eligible, invalid=invalid)
    return offer, receipt


class VisibleMapsTests(unittest.TestCase):
    def test_new_value_requires_prior_probe_then_loses_eligibility(self):
        state = VisibleMaps()
        self.assertEqual(tick(state, 1, 3, 3)[0]["choices"], [])
        _, second = tick(state, 2, 9, 9)
        self.assertEqual(len(second["proposed"]), 1)
        probe, admission = tick(state, 3, 4, 4)
        self.assertEqual(len(probe["probes"]), 1)
        self.assertEqual(probe["choices"], [])
        self.assertEqual(len(admission["published"]), 1)
        call, payment = tick(state, 4, 11, 11)
        self.assertEqual(call["choices"][0]["expected"], 11)
        self.assertTrue(call["choices"][0]["fresh"])
        self.assertEqual(payment["results"][0]["status"], "supported")
        lost, counterexample = tick(state, 5, 13, 10)
        self.assertEqual(counterexample["results"][0]["status"], "refuted")
        self.assertEqual(counterexample["withdrawn"][0]["id"], lost["choices"][0]["id"])
        self.assertEqual(tick(state, 6, 14, 14)[0]["choices"], [])

    def test_group_reuse_and_math_constants_cannot_teach(self):
        state = VisibleMaps()
        tick(state, 1, 3, 3)
        tick(state, 2, 9, 9)
        _, claim = tick(state, 3, 4, 4, group="1")
        self.assertFalse(claim["published"])
        self.assertEqual(tick(state, 4, 4, 4)[0]["choices"], [])
        self.assertEqual(tick(state, 5, 7, 7, group="4")[1]["results"][0]["status"], "unknown")
        view = dict(key=("anonymous", 1, 4), row=[100, 4225, 10, 20, 21, 100, 4225], limits=[[10, 10]])
        self.assertFalse(state.propose(view, 6)["choices"])
        self.assertFalse(tick(state, 6, 7, 7, invalid=("1",))[0]["choices"])

    def test_a_failed_broad_map_can_spawn_a_new_guard(self):
        state = VisibleMaps()
        def step(i, cmd, x, y):
            view = dict(key=("anonymous", 1, 4), row=[100, cmd, x, 20, 21, 100, 4225], limits=[[0, 50]])
            before = state.propose(view, i)
            q = state.settle(before, view, str(i), str(i-1), str(i), [y], True)
            return before, q
        for i in range(1, 4):
            step(i, 4225, i, i)
        _, broken = step(4, 8450, 10, 0)
        self.assertEqual(broken["proposed"][0]["guard"], 1)
        self.assertEqual(broken["proposed"][0]["negative"], "4")
        check, accepted = step(5, 4225, 14, 14)
        self.assertEqual(check["choices"], [])
        self.assertTrue(accepted["published"])
        valid, _ = step(6, 4225, 15, 15)
        self.assertEqual(valid["choices"][0]["expected"], 15)
        self.assertFalse(step(7, 8450, 18, 18)[0]["choices"])

    def test_erase_subsequent_support_and_discontinue_before_payment(self):
        state = VisibleMaps()
        for i in range(1, 6):
            tick(state, i, i, i)
        self.assertFalse(tick(state, 6, 6, 6, invalid=("4",))[0]["choices"])
        self.assertFalse(tick(state, 7, 7, 7)[0]["choices"])
        self.assertTrue(tick(state, 8, 8, 8)[0]["choices"])
        offer, result = tick(state, 9, 9, 9, eligible=False)
        self.assertTrue(offer["choices"])
        self.assertEqual(result["results"][0]["status"], "unknown")
        self.assertFalse(state.rows)

    def test_rederive_guard_from_visible_history_and_no_other_data(self):
        from collections import Counter
        from tests.bench.v22_visible_map_effects import rederive
        state = VisibleMaps()
        rows = []
        for i, (x, cmd, y) in enumerate([(2, 3, 2), (4, 3, 4), (5, 3, 5), (6, 3, 6), (7, 2, 0),
                                         (8, 3, 8), (9, 3, 9), (10, 3, 0), (11, 3, 11)], 1):
            row = [100, cmd, x, 20, 21, 100, 4225]
            view = dict(key=("anonymous", 1, 4), row=row, limits=[[0, 50]])
            offer = state.propose(view, i)
            rebuilt = rederive(rows, row, 0, 50, Counter())
            self.assertEqual([c["expected"] for c in offer["choices"]], [] if rebuilt is None else [rebuilt])
            state.settle(offer, view, str(i), str(i-1), str(i), [y], True)
            rows.append(dict(row=row, observed=y))

    def test_count_ids_follow_the_native_typed_wire(self):
        from tests.bench.v14_computation_process import digest
        state = VisibleMaps()
        tick(state, 1, 3, 3)
        draft = tick(state, 2, 4, 4)[1]["proposed"][0]
        self.assertEqual(draft["id"], "visible-trial/"+digest({k: x for k, x in draft.items() if k != "id"}))
        accepted = tick(state, 3, 5, 5)[1]["published"][0]
        self.assertEqual(accepted["id"], "visible-map/"+digest({k: x for k, x in accepted.items() if k != "id"}))

    def test_guarded_release_has_no_ancestor_without_consumed_refutation(self):
        from tests.bench.v22_visible_map_effects import guarded_lineage
        trials = {"first": dict(domain=[["q", 1, 4], 100, 1], guard=0, port=2, at=5, negative=None),
                  "next": dict(domain=[["q", 1, 4], 100, 1], guard=1, port=2, at=9, negative="e4")}
        publications = {"old": dict(trial="first", at=7), "new": dict(trial="next", at=11)}
        removed = {"old": dict(sequence=4, event="e4", published=True)}
        cases = [dict(event="e4", sequence=4, choice=dict(id="old", status="refuted")),
                 dict(event="e6", sequence=6, choice=dict(id="new", status="supported", fresh=True, expected=13),
                      opportunities=dict(unconditional=None))]
        proof, counts = guarded_lineage(trials, publications, removed, cases)
        self.assertEqual(counts["regenerated_on_used_failure"], 1)
        self.assertEqual(counts["regenerated_fill_supported"], 1)
        self.assertEqual(proof["next"]["tested"], [6])
        _, masked = guarded_lineage(trials, publications, removed, cases[1:])
        self.assertEqual(masked["regenerated_on_used_failure"], 0)
        self.assertEqual(masked["regenerated_fill_supported"], 0)
        modified = deepcopy(trials)
        modified["next"]["port"] = 5
        _, split = guarded_lineage(modified, publications, removed, cases)
        self.assertEqual(split["regenerated_on_used_failure"], 0)
