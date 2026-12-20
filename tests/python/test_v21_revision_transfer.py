import json
import os
from pathlib import Path
import unittest

from scripts.v21_revision_transfer import validate
from scripts.v21_support_preservation import bind_supports, checked_bindings
from scripts.v21_transfer_cost import checked_costs
from tests.bench.v14_computation_process import digest


class SupportTest(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("TDDE_TRANSFER_COST_CASE"), "Julia timed transfer")
    def test_cost_rotation_uses_the_original_workload(self):
        data = json.loads(Path(os.environ["TDDE_TRANSFER_COST_CASE"]).read_bytes())
        result = data["result"]
        self.assertEqual(checked_costs(result), data["report"]["costs"])
        row = result["costs"]["cycles"][1][0]
        for field, value in (("arm", 1), ("outputs", ""), ("total_ns", 0),
                             ("install_ns", False), ("rebuild_ns", -1), ("producer", "unbound")):
            prior, row[field] = row[field], value
            with self.assertRaises(ValueError):
                checked_costs(result)
            row[field] = prior
        result["answers"][0]["arms"][0]["work"] += 1
        with self.assertRaises(ValueError):
            checked_costs(result)

    def test_members_are_relative_types_and_absolute_occurrences(self):
        before = [[0, 3, 0, 3, 0]]
        after = [[3, 0, 0, 3, 0]]
        first = dict(event="a", before=before, after=after)
        second = dict(event="b", before=before, after=before)
        value = bind_supports([first, second])
        i = value["roles"].index(digest([[0, 0, 3]]))
        self.assertEqual(value["bindings"][0]["anchors"][i], [[1, 0], [3, 0]])
        self.assertEqual(value["bindings"][0]["missing"][i], [[1, 0]])
        self.assertNotIn(i+1, value["strategies"][0]["retained"])
        self.assertIn(i+1, value["strategies"][1]["retained"])
        self.assertIsNone(bind_supports([first, dict(second, before=[[9]*5])]))
        links = [dict(event="a", before="start", action=dict(id=6, x=1, y=0)),
                 dict(event="b", before="a", action=dict(id=6, x=3, y=0))]
        item = dict(use="support", sources=links, menu=[6], game="g", **value)
        packet = dict(value, game="g", menu=[6], receipts=links)
        checked_bindings([item], [packet])
        links[1]["action"]["x"] = 1
        with self.assertRaises(ValueError):
            checked_bindings([item], [packet])

    @unittest.skipUnless(os.environ.get("TDDE_SUPPORT_TRANSFER_CASE"), "Julia support replay")
    def test_joint_support_replay(self):
        data = json.loads(Path(os.environ["TDDE_SUPPORT_TRANSFER_CASE"]).read_bytes())
        self.assertTrue(data["result"]["supports"])
        self.assertEqual(validate(*(data[k] for k in ("edits", "knowledge", "problems", "result"))),
                         data["report"])
        sample = data["result"]["supports"][0]
        sample["receipts"][0]["action"] = {"id": 7}
        with self.assertRaises(ValueError):
            validate(*(data[k] for k in ("edits", "knowledge", "problems", "result")))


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
