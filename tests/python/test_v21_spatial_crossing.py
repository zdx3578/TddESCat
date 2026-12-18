"""Check crossing obligations from the original public arrays and pre-command specification."""

from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v14_public_validation import checked_spatial_probe
from scripts.v21_spatial_crossing import gap_on_lines, rotations, side_targets


class ShapeChecks(unittest.TestCase):
    def test_asymmetric_rotation_and_bounds(self):
        frame = [[0]*12 for _ in range(7)]
        frame[2][8] = frame[3][8] = 2
        frame[3][5] = 3
        q = dict(role=[[0, 0, 2], [0, 1, 2]], orientations=[], binding=dict(point=[8, 2], orientation=1),
                 forecast=dict(destination=[4, 2], orientation=None))
        self.assertEqual(len(rotations(q)), 2)
        # The horizontal alternative would occupy the reference column.
        self.assertFalse(side_targets(q, frame)[0])
        q["forecast"]["orientation"] = 1
        self.assertEqual(len(side_targets(q, frame)[0]), 1)
        frame[0][:2] = [2, 2]
        self.assertFalse(side_targets(q, frame)[0])

    def test_empty_column_and_exact_clearance(self):
        role = [(0, 0, 2), (1, 0, 2)]
        self.assertIsNone(gap_on_lines([(0, 0), (4, 0)], 0, role, [1, 0]))
        self.assertEqual(gap_on_lines([(0, 0), (1, 4), (2, 4)], 0, role, [1, 1]), 2)


@unittest.skipUnless(os.environ.get("TD_TEST_CROSSING"), "set TD_TEST_CROSSING to Julia service evidence")
class ServiceReplay(unittest.TestCase):
    def setUp(self):
        packet = json.loads(Path(os.environ["TD_TEST_CROSSING"]).read_text())
        self.contract, self.records = packet["contract"], packet["records"]
        self.cases = {case["name"]: case["row"] for case in packet["cases"]}

    def replay(self, contract, row):
        def receipt(ref):
            record = self.records[ref]
            return record["event"], record["response"]

        event, response = receipt(row["event"])
        _, prior = receipt(event["before_ref"])
        prediction = dict(predicted_values={"question-"+contract["question"]: contract},
                          event_reads=contract["spatial_probe"]["reads"])
        return checked_spatial_probe(contract, row, {}, prediction, event, prior, response, receipt)

    def test_all_receipts(self):
        for name, row in self.cases.items():
            with self.subTest(name=name):
                self.assertEqual(self.replay(self.contract, row), (row["status"], row["reason"]))

    def test_forecast_and_seen_support(self):
        original = self.cases["hollow"]
        for changed in (dict(axis=2), dict(expected=-1), dict(reference="unseen")):
            contract, row = deepcopy(self.contract), deepcopy(original)
            for entity in (contract, row):
                entity["spatial_probe"]["side_forecast"]["references"][0].update(changed)
            with self.assertRaisesRegex(ValueError, "crossing"):
                self.replay(contract, row)
        for name, field, value in (("hollow", "samples", [dict(phase=0, gap=-1)]),
                                   ("same-side", "status", "supported"),
                                   ("supported", "window", "sampled"),
                                   ("reference-moved", "status", "supported"),
                                   ("rotated-copy", "status", "supported"),
                                   ("level", "status", "supported")):
            row = deepcopy(self.cases[name])
            row["observed"]["side_forecast"][0][field] = value
            with self.assertRaisesRegex(ValueError, "raw ordered frames"):
                self.replay(self.contract, row)
