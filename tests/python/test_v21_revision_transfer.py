import json
import os
from pathlib import Path
import unittest

from scripts.v21_revision_transfer import validate


@unittest.skipUnless(os.environ.get("TDDE_TRANSFER_CASE"), "Read-only three-way public transfer")
class TransferTest(unittest.TestCase):
    def setUp(self):
        self.run = json.loads(Path(os.environ["TDDE_TRANSFER_CASE"]).read_bytes())

    def check(self):
        return validate(*(self.run[k] for k in ("edits", "knowledge", "problems", "result")))

    def test_reinduction(self):
        report = self.check()
        self.assertEqual(report, self.run["report"])
        self.assertGreater(len(report["changes"]), 0)
        self.run["result"]["regenerated"]["trial"]["trials"].pop()
        with self.assertRaises(ValueError):
            self.check()

    def test_changed_consumer(self):
        self.run["problems"][0]["strategies"][0]["menu"] = []
        with self.assertRaises(ValueError):
            self.check()

    def test_no_borrowed_arm(self):
        row = self.run["result"]["answers"][0]
        row["removed"] = row["arms"][2]
        with self.assertRaises(ValueError):
            self.check()

    def test_identical_row_retains_original(self):
        for task, row in zip(self.run["problems"], self.run["result"]["answers"], strict=True):
            if task["use"] == "pre_menu":
                for call in row["arms"][2]["execution"]["calls"]:
                    if call["mode"] == "learned" and len(call["minima"]) < len(task["strategies"]):
                        call["answer"]["requirements"][1]["source"] = task["strategies"][0]["event"]
                        with self.assertRaises(ValueError):
                            self.check()
                        return
        self.skipTest("No duplicate rows witnessed by these menus")
