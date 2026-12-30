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


if __name__ == "__main__":
    unittest.main()
