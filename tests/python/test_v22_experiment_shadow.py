"""Falsification checks for the no-dispatch experiment replay."""
from copy import deepcopy
import unittest

import numpy as np

from scripts.v22_generated_reads import original
from tests.bench.v22_experiment_shadow import check, compare, prospective, quotas, route_for


class ExperimentShadow(unittest.TestCase):
    def setUp(self):
        self.index = [dict(i=i, archive="sealed", number=i) for i in (1, 2)]
        self.quotas = list(quotas(self.index))
        self.frames = []
        self.issues = []
        image = np.zeros(4096, dtype=np.uint8)
        samples = []
        for i, before in enumerate(("a1", "r1"), 1):
            c = [1, -1, -1]
            prior = image.tobytes().hex()
            self.frames.extend([dict(i=i, reset=i == 1, prior=prior, menu=[1], command=c),
                                dict(i=i, windows=[prior])])
            self.issues.append(prospective(i, before, samples, image.reshape(64, 64), [1], c,
                                           51-i, "fixture"))
            samples.append(original(dict(event_id="r"+str(i), before_ref=before), c, image, [image]))

    def audit(self):
        return list(check(self.frames, self.index, self.quotas, self.issues, "fixture"))

    def test_an_answer_cannot_change_its_own_prospective_plan(self):
        rows = self.audit()
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "no_opportunity" for r in rows))
        self.frames[-1]["windows"] = ["01"*4096]
        self.assertEqual(self.audit(), rows)
        self.frames[1]["windows"] = ["01"*4096]
        with self.assertRaisesRegex(ValueError, "continuity"):
            self.audit()

    def test_shadow_replay_never_guesses_the_producer_from_the_ticket(self):
        old = deepcopy(self.issues)
        for issue in old:
            for plan in (issue["plan"], *issue["controls"].values()):
                self.assertEqual(plan.pop("frontier"), dict(pending=[], resumed=[]))
        def read(rows, current):
            return list(check(self.frames, self.index, self.quotas, rows, "fixture", waiting_protocol=current))
        self.assertEqual(read(old, False), self.audit())
        for rows, protocol in ((old, True), (self.issues, False)):
            with self.assertRaisesRegex(ValueError, "changed prospective experiment"):
                read(rows, protocol)

    def test_foreign_inputs_offers_and_controls_are_rejected(self):
        good = deepcopy(self.issues)
        for field, value in (("before", "r2"), ("reads", ["a1", "r1", "r2"]),
                             ("offers", [{}]), ("mode", "full"), ("build", "other")):
            self.issues = deepcopy(good)
            self.issues[1]["plan"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.audit()
        self.issues = deepcopy(good)
        self.issues[1]["controls"]["no_discovery"]["status"] = "proposal"
        with self.assertRaises(ValueError):
            self.audit()
        self.issues = deepcopy(good)
        self.issues[1]["route"] = {"kind": "experiment"}
        with self.assertRaises(ValueError):
            self.audit()

    def test_budget_prefix_and_completeness(self):
        for rows in (self.index, self.quotas, self.frames, self.issues):
            end = rows.pop()
            with self.assertRaises(ValueError):
                self.audit()
            rows.append(end)
        self.quotas[0]["remaining"] += 1
        with self.assertRaises(ValueError):
            self.audit()
        self.index[1]["number"] = self.index[0]["number"]
        with self.assertRaises(ValueError):
            list(quotas(self.index))

    def test_long_replay_keeps_dispatch_gaps_and_cannot_replace_short_history(self):
        index = [dict(i=1, archive="sealed", number=51), dict(i=2, archive="sealed", number=300)]
        with self.assertRaises(ValueError):
            list(quotas(index))
        budget = list(quotas(index, limit=300))
        self.assertEqual(budget, [dict(i=1, remaining=250), dict(i=2, remaining=1)])
        with self.assertRaises(ValueError):
            list(check(self.frames, index, budget, self.issues, "fixture", limit=300))
        with self.assertRaises(ValueError):
            list(check(self.frames, self.index, self.quotas, self.issues, "fixture", limit=300))
        for quota, row in zip(budget, self.issues, strict=True):
            row["plan"]["protection"]["remaining"] = quota["remaining"]
        terminal = self.issues[-1]
        for found in (terminal["plan"], *terminal["controls"].values()):
            found["status"] = "deadline"
        rows = list(check(self.frames, index, budget, self.issues, "fixture", limit=300))
        self.assertEqual(rows[-1]["status"], "deadline")
        with self.assertRaises(ValueError):
            list(check(self.frames, index, budget, self.issues, "fixture"))

    def test_unissued_and_extra_commands_cannot_enter_the_frozen_inventory(self):
        self.assertEqual(self.issues[0]["plan"]["proposal_inventory"], [[1, -1, -1]])
        for extra in ([], [[1, -1, -1], [2, -1, -1]], [[2, -1, -1]]):
            self.issues[0]["plan"]["proposal_inventory"] = extra
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                self.audit()

    def test_multivalued_readings_do_not_count_as_point_predictions(self):
        choice = dict(phase=0, sites=[1, 2], values=[2], reference=5)
        self.assertEqual(compare(choice, [np.array([5, 5]), np.array([2, 2])]), "candidate_only")
        self.assertEqual(compare(choice, [np.array([5, 5])]), "reference_only")
        self.assertEqual(compare(choice, [np.array([2, 5])]), "neither")
        choice["values"].append(5)
        self.assertEqual(compare(choice, [np.array([2, 2])]), "multiple")

    def test_original_route_uses_the_first_best_distinct_experiment(self):
        command = [1, -1, -1]

        def effect(y, width):
            return dict(members=[[i, y] for i in range(width)], guards=[], phase=0,
                        prior=0, value=1, rivals=[2], sources=["first", "second"],
                        evidence=[dict(value=1, sources=["first"]), dict(value=2, sources=["second"])])

        rows = {"a": effect(0, 1), "b": effect(1, 3), "c": effect(2, 3)}
        self.assertIsNone(route_for(rows, command, 1))
        self.assertIs(route_for(rows, command, 2)["effect"], rows["b"])
        # Overlapping sources do not support calibrated probabilities.
        rows["b"]["evidence"][0]["sources"].append("second")
        self.assertIs(route_for(rows, command, 2)["effect"], rows["c"])


class ConditionalHistory(unittest.TestCase):
    def test_no_confirmations_keeps_each_kind_of_measured_minimum(self):
        from tests.bench.v22_shadow_history import Prefix
        from collections import Counter
        a, b = [1, -1, -1], [2, -1, -1]
        prefix = np.zeros((3, 4096), dtype=np.uint8)
        prefix[:, :7] = [[1, 1, 1, 2, 2, 3, 3], [2, 2, 3, 4, 5, 4, 5], [1, 1, 1, 6, 6, 7, 7]]
        state = Prefix(1, prefix[0], discrimination=True)
        state.append(1, a, [prefix[1]])
        state.append(2, b, [prefix[2]])
        issue = prospective(3, "r2", state.samples, state.frame.reshape(64, 64), [1, 2], a, 48, "fixture",
                            reachability=True, extensions=True, discrimination=True)
        ranked, choices = state.prepare(issue, 48, Counter())
        self.assertEqual(len(ranked), 2)
        self.assertEqual(choices["fixed"]["problem"], choices["ranked"]["problem"])
        proof = issue["plan"]["frontier"]["discrimination"]
        self.assertTrue(all(s["affected"] == s["guaranteed"] == 0 for s in proof["scores"]))

    def test_the_first_offer_must_really_be_selected(self):
        from tests.bench.v22_shadow_history import reachable

        options = {1: 2, 3: 5}
        self.assertEqual(reachable({}, False, options, 5, "failure", 2), ({}, {}))
        states, changes = reachable({}, True, options, 5, "failure", 2)
        self.assertEqual(changes, {})
        self.assertEqual(states, {("refuted", 3): (2,)})
        states, changes = reachable(states, False, options, 5, "opportunity", 4)
        self.assertEqual(changes, {"refuted": (2, 4)})
        self.assertIn(("opportunity", 3), states)
        self.assertNotIn((None, None), states)
        _, changes = reachable(states, False, options, 5, "failure", 6)
        self.assertEqual(changes["opportunity"], (2, 4, 6))

    def test_different_histories_for_one_outcome_do_not_add_successes(self):
        from tests.bench.v22_shadow_history import counts

        events = [dict(problem="one", origin=c, ordinary_right=False, unchanged_right=False, latest_right=False)
                  for c in ("refuted", "opportunity")]
        delta = counts(dict(decisions={}, possible=events))
        self.assertEqual((delta["distinct_vs_ordinary"], delta["distinct_vs_all"]), (1, 1))
        self.assertEqual((delta["reachable_vs_all_refuted"], delta["reachable_vs_all_opportunity"]), (1, 1))

    def test_unavailable_port_returns_to_default_and_mixed_result_restricts(self):
        from tests.bench.v22_shadow_history import call, pay

        store = {}
        row = dict(problem="a", sites=[1, 2], trigger="failure", reference=8, prior=2,
                   options={0: 7, 3: 2}, latest=[7, 7])
        order = call(store, row)
        self.assertEqual(order["path"], "new")
        cases = pay(store, order, [7, 7], "r1")
        self.assertEqual((cases["errors"], store["a"]["port"]), (0, 0))
        self.assertEqual(call(store, row)["path"], "reuse")
        missing = call(store, dict(row, options={3: 2}))
        self.assertEqual((missing["path"], missing["port"]), ("reproof", 3))
        self.assertEqual(pay(store, missing, [2, 7], "r2")["errors"], 1)
        self.assertEqual(store["a"]["status"], "restricted")
        self.assertIsNone(store["a"]["port"])
        self.assertEqual(call(store, dict(row, problem="b"))["path"], "new")

    def test_retained_read_can_equal_another_input_without_losing_its_address(self):
        from tests.bench.v22_shadow_history import call, pay

        store = {}
        row = dict(problem="a", sites=[1], trigger="opportunity", reference=8, prior=3,
                   options={1: 2, 2: 5}, latest=None)
        result = pay(store, call(store, row), [5], "r1")
        self.assertEqual((result["errors"], result["retained"]), (1, 2))
        same = call(store, dict(row, options={1: 5, 2: 5}))
        self.assertEqual(same["port"], 2)
        pay(store, same, [5], "r2")
        self.assertEqual(call(store, row)["port"], 2)
        self.assertIsNone(result["latest"])


if __name__ == "__main__":
    unittest.main()
