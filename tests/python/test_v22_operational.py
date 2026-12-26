"""Fault injection into an actual frozen proposal produced by v22_response_admission.jl."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from scripts.v22_operational import audit_domain

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/v22_admission.json"


def verify(sample):
    return audit_domain(**sample, before="u", menu=[1, 2, 5, 6, 7])


class TestOperational(unittest.TestCase):
    def setUp(self):
        self.sample = json.loads(FIXTURE.read_text())

    def test_raw_members(self):
        proof = verify(self.sample)
        self.assertEqual(len(proof), 2)
        self.assertEqual({k for k in proof}, {s["supplier"] for s in self.sample["report"]["offers"]})
        for p in proof.values():
            self.assertEqual(p["events"], ["a", "b"])
            self.assertEqual(p["targets"], [(3, 2, 1, 0), (3, 3, 1, 0)])
            self.assertEqual(p["negative"], [(1, (6, 5, 2))])

    def test_post_selection_cannot_buy_credit(self):
        self.sample["report"]["supplements"] = [[6, 4, 3]]
        self.sample["candidates"].append(dict(action=dict(id=6, x=4, y=3)))
        self.assertEqual(len(verify(self.sample)), 2)
        self.sample["report"]["offers"][1]["admitted"] = True
        with self.assertRaises(ValueError):
            verify(self.sample)

    def test_ambiguous_translation(self):
        from hashlib import sha256
        import numpy as np

        self.sample["frame"][0][:] = self.sample["frame"][1][:] = [1, 9, 9, 9, 9, 9, 9]
        stamp = self.sample["report"]["stamp"]
        stamp["frame"] = sha256(np.asarray(self.sample["frame"], dtype=np.uint8).tobytes(order="F")).hexdigest()
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            verify(self.sample)

    def test_tampering(self):
        edits = {
            "history.1.after.2.2": 0, "history.0.prior.2.2": 7, "history.1.event": "later",
            "candidates.3.action.x": 2, "frame.0.0": 1, "report.capacity": 2, "report.events": ["b", "a"],
            "report.stamp.before": "x", "report.stamp.locked": True, "report.stamp.extent": [7, 6],
            "report.stamp.previous": "a", "report.stamp.menu": [1], "report.stamp.trials": 1,
            "report.programs.0.origins": [[1, 2]], "report.programs.0.atoms": [["a", [2, 1]]],
            "report.programs.0.obstruction": [1, 2], "report.programs.0.deletions": [[0, 0]],
            "report.programs.0.axes": ["offsets"], "report.programs.0.unresolved": 1,
            "report.programs.0.conflicts": [2], "report.programs.0.alternatives": [],
            "report.offers.0.group": 2, "report.offers.0.negative": 0, "report.offers.0.priority.0": 0,
            "report.offers.0.experiment": "verified", "report.offers.0.positive": 2,
            "report.offers.0.target": "other", "report.offers.0.basis": "fixed",
            "report.offers.0.supplier": "other", "report.offers.0.question": "wrong",
            "report.offers.0.command": [6, 3, 2], "report.offers.0.admitted": False,
            "report.domain.dropped": [], "report.domain.introduced": [], "report.domain.selected": [],
            "report.domain.protected": [[3, 2]], "report.domain.prior": [], "report.domain.excess": 1,
        }
        for key, value in edits.items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                sample = deepcopy(self.sample)
                ref = sample
                path = [int(t) if t.isdigit() else t for t in key.split(".")]
                for item in path[:-1]:
                    ref = ref[item]
                ref[path[-1]] = value
                verify(sample)

    def test_identity_witness(self):
        sample = self.sample
        r = sample["report"]
        r["offers"] = []
        r["programs"] = []
        # This point proposal has a zero-colour hold as its rival.
        sample["history"][0]["command"] = [6, 2, 1]
        sample["history"][1]["command"] = [6, 0, 1]
        sample["history"][1]["prior"][1][0] = sample["history"][1]["after"][1][0] = 0
        r["probes"] = [dict(command=[6, 4, y], prior=9, value=0, admitted=y == 2,
                            witness=dict(source="a", obstruction="b", offset=[-1, 0], reading=1,
                                         alternate=None, opposite=256, support=2)) for y in (2, 3)]
        sample["history"][0]["prior"][1][1:3] = [1, 9]
        self.assertEqual(verify(sample), {})
        r["probes"][0]["witness"]["alternate"] = 0
        with self.assertRaises(ValueError):
            verify(sample)
