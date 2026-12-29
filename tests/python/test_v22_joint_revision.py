import unittest
from copy import deepcopy

from tests.bench.v22_joint_revision import as_correction, pair, ready


class JointEvidence(unittest.TestCase):
    def example(self, latest, purpose="old", first=False):
        return dict(at=2*latest-5, purpose=purpose, first=first, verified=latest, ports=[1, 2],
                    events=[str(latest-3), str(latest-2)], dependencies=[str(latest-2)],
                    failure=dict(ports=[1]), target=[0, 1], rows=[(3, 5, 1), (3, 5, 2)],
                    query=(3, 5, 1), actual=0, support=[str(latest-3), str(latest-2), str(latest)])

    def test_only_first_conflict_of_the_new_role(self):
        self.assertTrue(ready(self.example(30), {"old"}))
        self.assertFalse(ready(self.example(40, "new"), {"old"}))
        self.assertTrue(ready(self.example(40, "new", True), {"old"}))
        self.assertFalse(ready(dict(self.example(30), actual=1), {"old"}))

    def test_union_rejects_shared_evidence_and_same_role(self):
        old, new = self.example(32), self.example(42, "new", True)
        self.assertIsNotNone(pair([old], new, {"old"}, {"donor"}))
        self.assertIsNone(pair([old], dict(new, purpose="old"), {"old"}, set()))
        self.assertIsNone(pair([old], new, {"old"}, {"32"}))
        self.assertIsNone(pair([dict(old, support=["42"])], new, {"old"}, set()))

    def test_foreign_program_or_failed_site_cannot_endorse_a_teacher(self):
        trial = dict(ports=[1, 2], purpose="correction", binding=None, events=["a", "b", "tested"],
                     groups=["q", "v", "passed"], target=[2, 3, 4], rows=[[0, 1, 2], [0, 3, 1], [0, 1, 3]],
                     program="two", at=36, members=[1], failure=dict(ports=[1], parent="def", event="tested"))
        other = deepcopy(trial)
        other["failure"]["parent"] = None
        other["method"] = None
        self.assertTrue(as_correction(trial, other, 1))
        self.assertFalse(as_correction(trial, other, 2))
        self.assertFalse(as_correction(trial, dict(other, method="other"), 1))
        self.assertFalse(as_correction(trial, dict(other, groups=["q", "v", "t"]), 1))
        self.assertFalse(as_correction(trial, dict(other, program="one"), 1))
