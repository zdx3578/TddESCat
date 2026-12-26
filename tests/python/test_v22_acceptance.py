from copy import deepcopy
from pathlib import Path
import unittest

from scripts.v22_acceptance import PROFILE, capacity, read, validate
from scripts.v21_collect import arguments


class V22Acceptance(unittest.TestCase):
    def test_frozen_search(self):
        spec = read(PROFILE)
        validate(PROFILE, spec)
        for section, field, value in (("search", "max_action_coordinates", 511),
                                      ("search", "allow_full_frame_context", False),
                                      ("search", "history_lengths", [0]),
                                      ("resources", "mode", "isolated"),
                                      ("stages", "public50", 49), ("stages", "public300", 305),
                                      ("versions", "cap", "0.1")):
            attempt = deepcopy(spec)
            attempt[section][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate(PROFILE, attempt)

    def test_one_budget_per_complete_main_loop(self):
        profile = read(PROFILE)
        for stage in ("public50", "public300"):
            period = profile["stages"][stage]
            solver = PROFILE.parent/profile["solver"]
            cmd = arguments("diagnostic", "id", Path("out"), Path("check"),
                            bundle=Path("bundle"), limit=period, agent=solver)
            self.assertEqual(cmd[3:6], ["-m", "scripts.v14_public_validation", "diagnostic"])
            self.assertEqual(cmd[cmd.index("--agent")+1], str(solver))
            self.assertEqual(int(cmd[cmd.index("--budget")+1]), period)
            self.assertNotIn("max_ordinary_actions", read(solver)["execution"])
            self.assertNotIn("--julia-opt-level", cmd)

    def test_capacity_only_changes_parallelism(self):
        policy = read(PROFILE)["resources"]
        cpu = dict(cores=8, available=200 << 30)
        ram = dict(cores=128, available=39 << 30)
        self.assertEqual(capacity(policy, cpu, None, "public50"), 2)
        self.assertEqual(capacity(policy, ram, 20, "public300"), 3)
        self.assertEqual(capacity(policy, ram, 1, "public50"), 1)
        with self.assertRaises(ValueError):
            capacity(policy, ram, -1, "public50")
        with self.assertRaises(ValueError):
            capacity(policy, dict(cpu, available=6 << 30), 1, "regression")
