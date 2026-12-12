import unittest
from itertools import product

from scripts.v14_public_diagnosis_audit import preservation_problem


class PreservationTest(unittest.TestCase):
    def test_minimal_extension(self):
        needs = [dict(action=dict(id=i)) for i in range(1, 4)]
        families = [[i for i in range(1, 4) if mask & (1 << (i-1))] for mask in range(8)]
        for menus in product(families, repeat=3):
            status, cover = preservation_problem(needs, [dict(event=i, menu=m) for i, m in enumerate(menus)])
            if any(len(m) == 3 for m in menus):
                self.assertEqual(status, "reuse_available")
                self.assertFalse(cover["selected"])
            else:
                self.assertEqual(status, "new_requirement")
                chosen = set(cover["selected"])
                self.assertTrue(all(chosen.difference(m) for m in menus))
                self.assertEqual({r["column"] for r in cover["deletion"]}, chosen)
                for witness in cover["deletion"]:
                    self.assertEqual(chosen.difference(menus[witness["source"]]), {witness["column"]})

    def test_unread_and_empty(self):
        self.assertEqual(preservation_problem([], [dict(menu=[])]), ("no_other_use", None))
        self.assertEqual(preservation_problem([1], []), ("no_success", None))
        self.assertEqual(preservation_problem([1], [dict(menu=None)]), ("await_readable_menu", None))
