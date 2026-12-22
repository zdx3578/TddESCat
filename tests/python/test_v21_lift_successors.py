from copy import deepcopy
import json
import os
from pathlib import Path
from unittest import TestCase

from scripts.v21_lift_conflicts import checked_lift_family, checked_lift_result, checked_lift_review


class Successors(TestCase):
    @staticmethod
    def action(problem, aid):
        return next(p for p in problem["probes"] if p["action"][0] == aid)

    def example(self, key):
        if key not in os.environ:
            self.skipTest("Supply output of tests/julia/v21_lift_successors.jl")
        return json.loads(Path(os.environ[key]).read_bytes())

    def test_verify_control_after_each_observation(self):
        sample = self.example("TDDE_LIFT_SUCCESSOR")
        q = sample["full"]
        found = checked_lift_family(q)
        self.assertEqual(list(found), [(1, -1, -1), (3, -1, -1)])
        marker, rows = found[1, -1, -1]
        live = dict(frame="f4", shape=[4, 5], actions=[1, 2, 3, 4, 5, 6])
        outcome = checked_lift_result(marker, rows, ["compatible", "compatible", "counterexample"],
                                      [True, False, False], successor=live)
        self.assertEqual(outcome, sample["actual"])
        self.assertIsNone(outcome["control_achieved"])
        for field in ("conditional", "guaranteed", "rank", "partial", "additional", "unresolved",
                      "guaranteed_cores", "readable_bits_log2", "bits_log2"):
            alternate = deepcopy(q)
            self.action(alternate, 1)["after"][field] = None
            with self.subTest(field=field), self.assertRaises(ValueError):
                checked_lift_family(alternate)
        for fault in ("tree", "new", "unread", "scope", "first", "source", "admissible", "loss", "wrong_rank"):
            alternate = deepcopy(q)
            safe = self.action(alternate, 1)
            risky = self.action(alternate, 3)
            lost = self.action(alternate, 2)
            if fault == "tree":
                safe["after"]["cells"][0]["tree"][-1]["action"] = [2, -1, -1]
            elif fault == "new":
                risky["after"]["cells"][-1]["conflicts"].clear()
            elif fault == "unread":
                safe["after"]["branches"].pop()
            elif fault == "scope":
                risky["after"]["cells"][0]["states"].append(8)
            elif fault == "first":
                alternate["probes"].reverse()
            elif fault == "source":
                lost["support"][0]["reads"].clear()
            elif fault == "admissible":
                lost["usable"] = True
            elif fault == "loss":
                lost["after"]["status"] = "open"
            else:
                safe["after"]["cells"][0]["rank"] = 0
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                checked_lift_family(alternate)

    def test_partial_reply_and_factored_root_reads(self):
        example = self.example("TDDE_LIFT_ROOT")
        q, review = example["gap"]["query"], example["direct_review"]
        found = checked_lift_family(q)
        self.assertEqual(checked_lift_review(review, q, found), [1, -1, -1])
        for changed in (dict(review, alternatives=[]), dict(review, selected=None),
                        dict(review, alternatives=[dict(review["alternatives"][0], preparation_rank=1)]),
                        dict(review, alternatives=[dict(review["alternatives"][0], elapsed_ns=-1)])):
            with self.assertRaises(ValueError):
                checked_lift_review(changed, q, found)
        marker, support = found[1, -1, -1]
        self.assertEqual([r["reads"] for r in support], [["r5"], ["r6"], ["r7"]])
        self.assertEqual({b["mask"] for b in marker["after"]["branches"]}, set(range(8)))
        for key in ("domain", "partial", "reads", "visibility"):
            trial = deepcopy(q)
            p = self.action(trial, 1)
            if key == "domain":
                trial["scope"]["proof"]["enabled"][1]["actions"].pop()
            elif key == "partial":
                next(b for b in p["after"]["branches"] if b["mask"] == 2)["survivors"].pop()
            elif key == "reads":
                p["support"][0]["reads"].append("r6")
            else:
                trial["scope"]["proof"]["projected_inputs"]["views"][1]["history"].append(3)
            with self.subTest(key=key), self.assertRaises(ValueError):
                checked_lift_family(trial)
