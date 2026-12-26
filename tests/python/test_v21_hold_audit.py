from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

import numpy as np

from scripts.v21_hold_audit import HoldAudit, condition, reading
from scripts.v21_ordered import check_order
from scripts.v21_action_category import verify_category


class Holds(unittest.TestCase):
    def setUp(self):
        self.cmd = (6, 0, 0)
        self.menu = (6, 1)
        self.image = bytes([4, 4, 4, 8])
        self.audit = HoldAudit()

    def observe(self, k, ident, *, frames=None):
        value = bytes([4, 4, 4, k])
        self.audit.observe(ident, value, 2, self.menu, self.cmd, frames or [value])

    def ask(self):
        rows = self.audit.cells[self.audit.key(self.image, 2, self.menu, self.cmd)]
        return condition(rows, self.audit.previous, self.image, 2, self.cmd, 1, None)

    def test_aliases_and_resets(self):
        sample = reading(self.image, 2, self.cmd, self.audit.previous)
        self.assertEqual(sample[2:], (5, -1, -1, -1, -1))
        self.assertEqual(reading(self.image, 2, (1, -1, -1), self.audit.previous)[:3], (-1, -1, -1))
        for k in range(3):
            self.observe(2*k, str(k))
        self.assertEqual(self.ask()["support"], ["0", "1", "2"])
        self.audit.restart()
        self.assertEqual(self.ask()["mask"], 0)
        self.audit.restart(clear=True)
        self.assertIsNone(self.ask())
        for k in range(4):
            self.observe(1, str(k))
        self.assertIsNone(self.ask())

    def test_restore_and_repeat(self):
        for k in range(4):
            self.observe(k, str(k))
        self.observe(5, "restore", frames=[self.image, bytes([4, 4, 4, 5])])
        self.observe(7, "follow")
        self.assertIsNone(self.ask())
        self.observe(8, "same")
        self.assertIsNone(self.ask())

    def test_cannot_turn_uncertainty_into_success(self):
        order = dict(status="induced_hold", version=1, count=1, windows=[[]], unknown="none",
                     sources=["0", "1", "2"], counterexamples=[])
        image = np.zeros((3, 3), dtype=np.uint8)
        with self.assertRaises(ValueError):
            check_order(order, image, set(), False, set(order["sources"]), self.cmd)
        with self.assertRaises(ValueError):
            check_order(order, image, {(0, 0, 1, 2)}, True, set(order["sources"]), self.cmd)
        self.assertEqual(len(check_order(order, image, set(), True, set(order["sources"]), self.cmd)), 1)

    @unittest.skipUnless(os.getenv("TDDE_HOLD_CASE"), "needs Julia hold evidence")
    def test_julia_hold_uses_a_real_minimal_cut(self):
        data = json.loads(Path(os.environ["TDDE_HOLD_CASE"]).read_bytes())
        width = data["width"]
        for r in data["evidence"]:
            self.audit.observe(r["event"], bytes.fromhex(r["start"]), width, r["menu"], r["command"],
                               tuple(map(bytes.fromhex, r["images"])))
        t = data["ticket"]
        args = bytes.fromhex(data["screen"]), width, data["menu"], tuple(t["forecast"]["command"])
        self.audit.prepare(t, *args)
        self.assertEqual(t["holding"]["mask"], 2)
        if t["category"]:
            self.assertEqual(verify_category(t["category"])["cap_agreed"], 4)
            for field in ("covers", "equalizers"):
                forged = deepcopy(t)
                forged["category"][field] = []
                with self.assertRaises(ValueError):
                    self.audit.prepare(forged, *args)
        for key, value in (("mask", 4), ("support", ["1", "2", "3"]), ("seed", ["future"]),
                           ("count", 2), ("sources", ["1", "2", "3"])):
            forged = deepcopy(t)
            forged["holding"][key] = value
            with self.assertRaises(ValueError):
                self.audit.prepare(forged, *args)
        forged = deepcopy(t)
        forged["holding"] = None
        forged["generation"]["ordered"]["status"] = "uncertain"
        forged["forecast"]["expects_empty"] = False
        with self.assertRaises(ValueError):
            self.audit.prepare(forged, *args)
