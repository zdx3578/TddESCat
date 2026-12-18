"""Recompute the per-role frozen questions and reject cross-role evidence."""
import copy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_effect_readers import port_condition, settle_effects, verify_binding
from tests.bench.v14_computation_process import digest


class PerPort(unittest.TestCase):
    def test_boundary(self):
        record = dict(rule="r", command=[6, 3, 4], port=1, support=["p"], refuted=["n"],
                      unknown=["x"], status="fitted", branches=[dict(atoms=[{}], witnesses=["p"])])
        row = dict(record, version=digest(record), applicable="proven")
        condition = dict(reads=["p", "n", "x"], ports=[row])
        evidence = dict(rule="r", command=[6, 3, 4], effects=[{}])
        self.assertEqual(port_condition(condition, evidence, 1)["version"], row["version"])
        for wrong in (dict(command=[6, 4, 3]), dict(port=2), dict(unknown=["n"]),
                      dict(branches=[dict(atoms=[{}], witnesses=["x"])]), dict(status="pending")):
            changed = dict(record, **wrong)
            altered = dict(condition, ports=[dict(changed, version=digest(changed), applicable="proven")])
            with self.assertRaises(ValueError):
                port_condition(altered, evidence, 1)

    @unittest.skipUnless(os.getenv("TDDE_PORT_CASE"), "requires the Julia port fixture")
    def test_recorded(self):
        record = json.loads(Path(os.environ["TDDE_PORT_CASE"]).read_text())
        prior = dict(frame=[record["frame"]], action_input=dict(id=2))
        bound = record["bound"]
        verify_binding(bound, record, prior, record["readers"], {})
        outcome = settle_effects(record["row"], bound, record["observations"], lambda *_: "separated")
        self.assertEqual(outcome, record["answer"])
        for field, value in (("command", [2, -1, -1]), ("applicable", "disproven"), ("support", ["two"])):
            altered = copy.deepcopy(bound)
            altered["rejections"][0]["condition"]["ports"][1][field] = value
            with self.assertRaises(ValueError):
                verify_binding(altered, record, prior, record["readers"], {})
