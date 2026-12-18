import json
import os
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.v14_public_validation import semantic_digest
from tests.bench.v21_contrast_dimensions import ground_contrast, read_contrast


class GapReader(unittest.TestCase):
    def test_nearest_excludes_subject_and_unknown_reference(self):
        node = dict(op="minimum_l1", pigment=4, exclude="support")
        code = dict(op="gap_threshold", input=node, minimum=2, positive=True)
        definition = dict(name="contrast_" + semantic_digest(code), role="support", unit="pixel",
                          version=1, comparison="implies", program=code, clock="command", frame="subject",
                          phase="before", uses=["experiment", "plan", "predict", "verify"])
        atom = dict(kind="contrast_dimension", definition=definition)
        support = [[0, 0, 4]]
        self.assertIs(read_contrast(atom, [[4, 0, 4]], support, []), True)
        self.assertIs(read_contrast(atom, [[4, 4, 0]], support, []), False)
        self.assertIsNone(read_contrast(atom, [[4, 0, 0]], support, []))
        for change in (dict(pigment=True), dict(exclude="none"), dict(op="maximum_l1")):
            invalid = deepcopy(atom)
            invalid["definition"]["program"]["input"].update(change)
            with self.assertRaises(ValueError):
                read_contrast(invalid, [[4, 0, 4]], support, [])

    @unittest.skipUnless(os.environ.get("TDDE_GAP_CASE"), "Julia role distance examples")
    def test_julia_frozen_threshold(self):
        data = json.loads(Path(os.environ["TDDE_GAP_CASE"]).read_text())
        for case in data["cases"]:
            def raw(ref):
                self.assertEqual(ref, "before")
                return dict(frame=[case["frame"]])
            operand = dict(before="before", default=1, roles=[dict(support=case["support"])])
            answer = ground_contrast(data["atom"], {}, raw, "before", operand, 1)
            self.assertEqual(case["truth"], {None: "unknown_truth", True: "proven", False: "disproven"}[answer])
            self.assertIsNone(ground_contrast(data["atom"], {}, raw, "later", operand, 1))
