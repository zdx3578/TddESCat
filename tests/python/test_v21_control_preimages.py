from pathlib import Path
from types import SimpleNamespace
import os
import tempfile
import unittest

from tests.bench.v21_control_preimages import alternatives, diagnose, native


def case(*known, missing=0, untried=0):
    return dict(target=2, known=known, commands=tuple(range(4)), rival=0, selected=1,
                original=1, absent=[], total_untried=untried, undisplayed=missing)


class CandidatePreimages(unittest.TestCase):
    def test_coverage_is_joint_and_rival_is_independent(self):
        blocked = diagnose(case((0, 2, 1, 0), (1, 2, 2, 1)))
        self.assertEqual(blocked["reason"], "shared")
        self.assertEqual(blocked["counts"]["strict"], 0)
        self.assertEqual(blocked["counts"]["reached"], 1)
        unused = diagnose(case((0, 2, 0, 0), (1, 2, 1, 1), (2, 2, 2, 0)))
        self.assertEqual(unused["reason"], "unused")
        self.assertEqual(unused["counts"]["attainable"], 1)
        self.assertEqual(unused["joint"], [])
        self.assertEqual(unused["counts"]["boundaries"], 1)

    def test_partial_union_and_unattempted_inputs(self):
        partial = case((0, 2, 0, 1), (1, 2, 1, 0), (3, 2, 1, 1))
        self.assertEqual(diagnose(partial)["reason"], "no_common_command")
        self.assertEqual(diagnose(partial)["counts"]["menu_exhausted"], 1)
        partial.update(undisplayed=1, total_untried=2)
        self.assertEqual(diagnose(partial)["reason"], "missing_site")
        self.assertEqual(diagnose(partial)["counts"]["possibly_extend"], 1)
        self.assertEqual(diagnose(partial)["counts"]["missing_click"], 1)
        partial["absent"] = [3, 4]
        self.assertEqual(diagnose(partial)["counts"]["missing_simple"], 1)
        self.assertEqual(diagnose(partial)["counts"]["missing_click"], 0)
        partial["known"] = [(1, 2, 2, 0)]
        with self.assertRaises(ValueError):
            diagnose(partial)

    def test_full_screen_click_domain_and_isolation(self):
        menu = SimpleNamespace(menu=[1, 2, 6, 7], height=5, width=10)
        self.assertEqual(alternatives(menu, ((1,-1,-1), (6,4,2))), 50)
        menu.height = 75
        self.assertEqual(alternatives(menu, ()), 642)

    @unittest.skipUnless(os.getenv("V21_HISTORY_GAP") and os.getenv("V21_HISTORY_ROOTS"),
                         "needs native GAP and CAP")
    def test_native_preimages(self):
        with tempfile.TemporaryDirectory() as temp:
            normal = case((0, 2, 0, 1), (1, 2, 2, 0), (2, 2, 2, 1), (3, 2, 2, 1))
            empty = case((0, 2, 1, 1), (1, 2, 1, 0))
            full = case((0, 2, 2, 1), (1, 2, 2, 1))
            checks = native({"first": [normal], "none": [empty], "all": [full]}, os.environ["V21_HISTORY_GAP"],
                            os.environ["V21_HISTORY_ROOTS"], Path(temp) / "gap.log")
            self.assertEqual((checks["requests"], checks["commands"], checks["compressed"]), (3, 8, 6))
