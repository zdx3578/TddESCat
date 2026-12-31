"""The terminal projection has its own pre-dispatch contract."""
import copy
import unittest
import numpy as np

from scripts import v22_motion_revisions as motion
from scripts import v22_motion_composition as images

C = (1, -1, -1)


def frame(t):
    a = np.zeros((14, 16), dtype=np.uint8)
    a[4:6, t+1:t+3] = [1, 2] if not t % 2 else [2, 1]
    a[0, :2*t//3] = 3
    return a


class MotionComposition(unittest.TestCase):
    def setUp(self):
        self.review = motion.MotionReview()
        for t in range(1, 5):
            self.review.observe(str(t), C, frame(t-1), frame(t))
            if t == 3:
                self.assertIsNone(motion.commitment(self.review.plan("a", "3", frame(3), [C], {}), C))
        self.plan = self.propose()
        self.ticket = motion.commitment(self.plan, C)
        self.claim, = [p["composition"] for r in self.plan["models"] for p in r["predictions"]
                       if "composition" in p]

    def propose(self, **kwargs):
        return self.review.plan("a", "4", frame(4), [C], {}, **kwargs)

    def score(self, a):
        item, = [x["composition"] for x in motion.measure(self.plan, C, frame(4), [a])["details"]
                 if "composition" in x]
        return item

    def test_same_seal_different_readers(self):
        self.assertEqual(self.ticket["binding"], "d1459459408bbe89d279fafec69caefeeca5dc8cc82933fb5b905c6846256b3a")
        self.assertEqual(self.ticket["sources"], ["1", "2", "3", "4"])
        self.assertEqual(self.ticket["forecast"], [(0, 2, 0, 0, 3), (0, 5, 4, 1, 0), (0, 7, 4, 0, 1),
                                                  (0, 5, 5, 1, 0), (0, 7, 5, 0, 1)])
        self.assertEqual(self.claim["corrected"]["claimed"], [70, 71, 72, 86, 87, 88])
        self.assertIsNone(images.join(frame(4), dict(self.claim["corrected"], claimed=[3]),
                                      self.claim["external"], ()))
        self.assertEqual(len(self.claim["refs"]), 4)
        self.assertIsNone(motion.commitment(self.plan, (2, -1, -1)))
        for k in (self.claim["refs"][0], "1"):
            fresh = motion.commitment(self.propose(invalid={k}), C)
            self.assertEqual(fresh["sources"], ["2", "3", "4"])
            self.assertNotEqual(fresh["binding"], self.ticket["binding"])
            self.assertNotIn(k, fresh["witnesses"][0]["refs"])
        for k in self.claim["refs"][1:] + [self.claim["ref"], self.claim["id"], "2"]:
            self.assertIsNone(motion.commitment(self.propose(invalid={k}), C))
        for mode in ("no_failure", "no_discovery", "no_retention"):
            self.assertIsNone(motion.commitment(self.propose(mode=mode), C))
        self.assertIsNone(motion.commitment(self.propose(clock="removed"), C))
        self.assertEqual(self.plan, self.propose())

    def test_independent_losses(self):
        ok = self.score(frame(5))
        self.assertTrue(ok["complete"] and ok["corrected"]["local_match"] and ok["outside"]["correct"])
        self.assertFalse(ok["corrected"]["complete"] or ok["old_joined"] or ok["baseline"]["local_match"])
        bad = frame(5)
        bad[0, 2] = 0
        changed = self.score(bad)
        self.assertTrue(changed["corrected"]["local_match"])
        self.assertFalse(changed["outside"]["correct"] or changed["complete"])
        bad = frame(5)
        bad[4:6, 6:8] = [1, 2]
        changed = self.score(bad)
        self.assertFalse(changed["corrected"]["local_match"] or changed["complete"])
        self.assertTrue(changed["outside"]["correct"])
        bad = frame(5)
        bad[4, 5] = 4
        self.assertEqual(self.score(bad)["corrected"]["holes"], [70])
        self.assertFalse(self.score(frame(4))["corrected"]["local_match"])
        altered = copy.deepcopy(self.claim)
        altered["forecast"].pop()
        with self.assertRaises(ValueError):
            images.score(altered, frame(4), frame(5))
        with self.assertRaises(ValueError):
            images.score(self.claim, frame(3), frame(5))
        self.assertEqual(self.plan, self.propose())

    def test_only_use_frozen_substitutions(self):
        def diagnose(after):
            result = images.diagnosis(self.ticket, frame(4), after)
            self.assertFalse(result["authority"])
            path, = result["paths"]
            return path

        self.assertEqual(diagnose(frame(5))["needs"], [])
        bad = frame(5)
        bad[0, 2] = 0
        self.assertEqual(diagnose(bad)["repairs"], [["external"]])
        bad[4:6, 6:8] = [1, 2]
        self.assertEqual(diagnose(bad)["needs"], ["palette", "external"])
        self.assertEqual(diagnose(bad)["repairs"], [["conditional", "external"]])
        bad[0, 2] = 3
        self.assertEqual(diagnose(bad)["needs"], ["palette"])
        self.assertEqual(diagnose(bad)["repairs"], [["conditional"]])
        bad = frame(4)
        bad[0, 2] = 3
        blocked = diagnose(bad)
        self.assertEqual(blocked["needs"], ["movement"])
        self.assertTrue(blocked["occluded"])
        self.assertEqual(blocked["vacant"], [])
        self.assertIsNone(blocked["paint"])
        self.assertEqual(blocked["other"], [])
        bad = frame(5)
        bad[4, 5] = 4
        self.assertEqual(diagnose(bad)["needs"], ["fill"])
        self.assertEqual(diagnose(bad)["vacant"], [70])
        bad = frame(5)
        bad[4, 6] = 0
        self.assertEqual(diagnose(bad)["needs"], ["support"])
        self.assertEqual(images.repairs(dict(complete=False, local_only=True, baseline=True, old_joined=True)),
                         [["conditional"], ["external"]])
        corrupted = copy.deepcopy(self.ticket)
        corrupted["witnesses"][0]["decomposition"]["claimed"].pop()
        with self.assertRaises(ValueError):
            images.diagnosis(corrupted, frame(4), frame(5))
        with self.assertRaises(ValueError):
            images.diagnosis(self.ticket, frame(3), frame(5))
        self.assertEqual(self.plan, self.propose())
