import copy
import json
import os
import unittest
from pathlib import Path

from tests.bench.v14_construction_process import check_extent_inversion, components
from tests.bench.v16_relation_evidence import guard_method_replay


class ExtentTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("TDDE_EXTENT_CASES"), "Julia relation certificates")
    def test_program_and_witnesses(self):
        packet = json.loads(Path(os.environ["TDDE_EXTENT_CASES"]).read_bytes())
        cert = packet["certificate"]
        for rec in cert["incidence_views"]:
            selected = [c for c in cert["candidates"] if "derived_extent" in c
                        and c["connectivity"] == rec["connectivity"]]
            self.assertTrue(selected)
            check_extent_inversion(rec, cert["comparison"], selected)
            wrong = copy.deepcopy(selected)
            wrong[0]["derived_extent"]["reads"][0][1] = "unrelated"
            with self.assertRaisesRegex(ValueError, "another binding"):
                check_extent_inversion(rec, cert["comparison"], wrong)
            for a, b in ((False, False), (True, False), (False, True), (True, True)):
                frame = [[0] * 9 for _ in range(7)]
                frame[3][2:5] = [2 if a else 0, 9, 3 if b else 0]
                for candidate in selected:
                    actual = guard_method_replay(packet, candidate, frame, dict(support=[[3, 3, 9]]), components)
                    self.assertEqual(actual, "proven" if a != b else "disproven")
