import copy
import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_timing_split import compare_timing, evaluate, witness, ROLES


class TimingSplit(unittest.TestCase):
    @unittest.skipUnless(os.getenv("TDDE_TIME_SPLIT"), "requires three original public prefixes")
    def test_clock_overlap_and_action_divergence(self):
        root = Path(os.environ["TDDE_TIME_SPLIT"])
        paths = [root / ("handoff86-" + a) for a in ("normal", "omit", "restore")]
        report = json.loads((root / "join81-apply.json").read_bytes())
        readings = json.loads((root / "split86a.json").read_bytes())
        result = compare_timing(report, readings, paths)
        self.assertEqual(result, json.loads((root / "pair86a.json").read_bytes()))
        self.assertTrue(result["common_history_alone_insufficient"])
        self.assertFalse(result["control"])
        self.assertEqual(result["comparable_prefixes"], 1)
        for name, matched in (("direct", 52), ("lag", 2), ("cadence", 2)):
            model = result["models"][name]
            self.assertEqual([s["matched"] for s in model["scores"]], [matched] * 3)
            self.assertEqual(model["differed"], name == "direct")
            self.assertEqual(model["full_endpoint"], name == "direct")
            self.assertEqual(model["origins"], ["unknown"] * 3)
        arms = [witness(p, report["runs"][k], r, 23) for p, k, r in zip(paths, ROLES, readings, strict=True)]
        for edit in (lambda a: a[1].update(command=a[0]["command"]),
                     lambda a: a[2]["prior"].pop(),
                     lambda a: a[1]["ticket"]["lag"].update(endpoint=2),
                     lambda a: a[1]["ticket"]["cadence"].update(endpoint=2),
                     lambda a: a[2]["ticket"]["direct"].update(endpoint=1)):
            mutated = copy.deepcopy(arms)
            edit(mutated)
            with self.assertRaises(ValueError):
                evaluate(mutated)
        run = copy.deepcopy(report["runs"]["recorded"])
        run["events"][1]["blob"] = "changed"
        with self.assertRaises(ValueError):
            witness(paths[0], run, readings[0], 23)
