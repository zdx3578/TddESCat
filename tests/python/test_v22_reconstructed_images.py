from contextlib import ExitStack
import unittest
from unittest.mock import patch

from scripts import v22_motion_revisions as motion
from scripts import v22_motion_composition as images
from scripts import v22_residual_processes as residual
from scripts.v22_reconstructed_images import LANGUAGE, Reconstruction
from tests.python.test_v22_motion_composition import C, frame


class RebuiltImages(unittest.TestCase):
    def test_no_specialized_discovery(self):
        with ExitStack() as stack:
            for module, names in ((motion, ("discover", "member_equations", "displacement", "predict",
                                             "internal_program", "transfer")),
                                  (residual, ("clocks", "path", "extend_path"))):
                for name in names:
                    stack.enter_context(patch.object(module, name, side_effect=AssertionError(name)))
            r = Reconstruction()
            self.assertEqual(r.issue(C)["state"], "no_consumer")
            for i in range(1, 6):
                report = r.observe(str(i), C, frame(i-1), frame(i))
                self.assertEqual(report["joint"], 1)
            a = r.issue(C)
            self.assertFalse(a["authority"])
            self.assertEqual(a["image"]["binding"],
                             "e5972ba447a15e70b1aba960f1c9dd53016724e23b67fab41e29f49740a3f46c")
            outcome = frame(5)
            for _, x, y, old, new in a["image"]["forecast"]:
                self.assertEqual(old, outcome[y, x])
                outcome[y, x] = new
            self.assertTrue((outcome == frame(6)).all())
            self.assertEqual(a, r.issue(C))
            self.assertIsNone(r.issue(C, clock=False)["image"])
            self.assertIsNone(r.issue(C, method=False)["image"])
            for key in (LANGUAGE, "4", a["image"]["id"]):
                self.assertIsNone(r.issue(C, {key})["image"])
            self.assertTrue(all(not row["pieces"] for row in r.review.models.values()))
            with self.assertRaises(ValueError):
                r.observe("6", C, frame(4), frame(6))
        result, = images.diagnosis(a["image"], frame(5), frame(6))["paths"]
        self.assertTrue(result["matches"]["complete"])

    def test_incomplete_is_not_a_negative_result(self):
        r = Reconstruction(budget=0)
        self.assertEqual(r.observe("1", C, frame(0), frame(1))["state"], "pending")
        self.assertEqual(r.issue(C)["state"], "pending")
        self.assertIsNone(r.issue(C)["image"])
        self.assertEqual(r.issue(C, method=False)["state"], "removed")
        with self.assertRaises(ValueError):
            Reconstruction(budget=-1)
