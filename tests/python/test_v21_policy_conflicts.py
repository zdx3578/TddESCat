import json
import os
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.v20_control import checked_control_front
from scripts.v21_policy_conflicts import minimal_cores
from tests.bench.check_real_public import projection_guarantees


class ConflictFamilies(unittest.TestCase):
    def test_hidden_ternary_conflict_and_cutoff(self):
        def evaluate(cell):
            return "conflict" if {1, 2, 3} <= set(cell) or {2, 4} <= set(cell) else "solved"

        result = minimal_cores(evaluate, range(1, 5))
        self.assertEqual(sorted(result["cores"]), [[1, 2, 3], [2, 4]])
        self.assertEqual(result["status"], "closed")
        self.assertEqual(minimal_cores(evaluate, range(1, 5), 1)["status"], "work_limit")
        self.assertEqual(minimal_cores(lambda _: "open", [1, 2])["status"], "open")

    @unittest.skipUnless(os.environ.get("TDDE_CONFLICT_CASE"), "Julia conflict frontier")
    def test_projection_rebuild_and_mutations(self):
        data = json.loads(Path(os.environ["TDDE_CONFLICT_CASE"]).read_text())
        successor, ranks, missing, stopped = projection_guarantees(data["proof"])
        self.assertFalse(missing or stopped)
        checked_control_front(data, successor, ranks)
        if data["conflict_family_version"] == 2:
            bad = deepcopy(data)
            bad["control_front"][0]["separation"]["guaranteed"] = 1
            with self.assertRaises(ValueError):
                checked_control_front(bad, successor, ranks)
        for field, value in (("added", 0), ("unread", None), ("remaining", 0), ("open", True)):
            bad = deepcopy(data)
            bad["control_front"][0]["conflicts"][field] = value
            with self.assertRaises(ValueError):
                checked_control_front(bad, successor, ranks)
        for bad in (dict(data, conflict_family_version=True), dict(data, control_front=data["control_front"][::-1])):
            with self.assertRaises(ValueError):
                checked_control_front(bad, successor, ranks)
