import json
import os
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.v21_contrast_origins import check_origins
from scripts.v21_effect_readers import port_condition
from tests.bench.v14_computation_process import digest


@unittest.skipUnless(os.environ.get("TDDE_ORIGIN_CASE"), "Julia joint and marginal proofs")
class OriginTest(unittest.TestCase):
    def setUp(self):
        packet = json.loads(Path(os.environ["TDDE_ORIGIN_CASE"]).read_bytes())
        self.packet = packet
        self.condition = packet["c"]
        self.evidence = dict(rule="pair", command=[1, -1, -1], effects=[{}, {}])

    def test_local_does_not_license_joint(self):
        for slot in (1, 2):
            port_condition(self.condition, self.evidence, slot)
        p = self.packet
        self.assertTrue(any(o["exceptions"] for o in p["origins"]))
        check_origins(p["origins"], p["joint_atoms"], dict(kind="joint", rule="pair"),
                      self.condition["reads"], {k: k == "both" for k in p["ids"]})

    def test_reordered_read_origins(self):
        condition = deepcopy(self.condition)
        row = condition["ports"][0]
        origin = row["origins"][0]
        source = origin["sources"][0]
        if "positions" not in source:
            self.assertNotIn("evaluation", source)
            return
        positions = source["positions"]["measure"]
        self.assertNotEqual(positions[0], positions[-1])
        positions[0], positions[-1] = positions[-1], positions[0]
        origin["version"] = digest({k: v for k, v in origin.items() if k != "version"})
        row["version"] = digest({k: v for k, v in row.items() if k not in ("version", "applicable")})
        with self.assertRaisesRegex(ValueError, "Changed local column source or position"):
            port_condition(condition, self.evidence, 1)

    def test_rehashed_counterfeit(self):
        for edit in ("count", "slot", "exception", "omit", "stale"):
            condition = deepcopy(self.condition)
            row = condition["ports"][0]
            o = row["origins"][0]
            if edit == "count":
                o["sources"][0]["counts"][0] += 1
            if edit == "slot":
                o["consumer"]["slot"] = 2
            if edit == "exception":
                o["exceptions"].append("absent")
            if edit == "omit":
                o["trials"].pop()
            if edit == "stale":
                condition["reads"].remove("pre-neither")
            o["version"] = digest({k: v for k, v in o.items() if k != "version"})
            row["version"] = digest({k: v for k, v in row.items() if k not in ("version", "applicable")})
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                port_condition(condition, self.evidence, 1)
