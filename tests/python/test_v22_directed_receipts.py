"""Rebuild both directions and each endpoint from the paired Julia fixture."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v22_directed_receipts import verify, verify_service


class Directed(unittest.TestCase):
    def test_receipts(self):
        if "TDDE_DIRECTED_CASES" not in os.environ:
            self.skipTest("Needs paired journal")
        data = json.loads(Path(os.environ["TDDE_DIRECTED_CASES"]).read_bytes())
        self.assertEqual(len(data), 8)
        settings = dict(numerical=True, goal=True, structural=True, work=256, readers=8)

        def audit(x, opts=settings):
            d, check = x["decision"], x["check"]
            verify(opts, x["event"], d, check, x["previous"], x["response"], read=True)
            for c in x["contracts"]:
                if "reverse_probe" in c:
                    self.assertEqual(verify_service(d, c, x["event"], check), ("resolved", "directed_measured"))

        for case in data:
            audit(case)
        case = data[1]
        self.assertTrue(case["check"]["reverse_experiment"]["changed"])
        with self.assertRaises(ValueError):
            audit(case, dict(settings, goal=False))
        for change in ("measured", "seed", "ranked", "group", "judgment", "image", "source"):
            forged = deepcopy(case)
            paid = forged["check"]["reverse_experiment"]
            if change == "seed":
                paid["score"]["seed"][0] += 1
            elif change == "judgment":
                paid["facts"][0]["outcome"] = "supported"
            elif change == "image":
                forged["previous"]["frame"][0][0][0] += 1
            elif change == "source":
                frozen = forged["decision"]["task_arbitration"]["source_replay"]["contrasts"]
                next(x for x in frozen if x["source"] == "reverse_experiment")["removed"] = []
            else:
                paid[change] = not paid[change]
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit(forged)
