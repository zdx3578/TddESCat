import unittest
from itertools import product

from scripts.v14_public_diagnosis_audit import checked_diagnosis_consumptions, preservation_problem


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


class DiagnosisPublicationTest(unittest.TestCase):
    def test_separate_cutoffs_for_same_window(self):
        # The chain is indexed backwards. The middle publication cannot
        # consume work closed in the subsequent recovery of the same step.
        order = {"recovery": 0, "timeout": 1, "prior": 2}
        offers = {i: dict(id=i, window=10, owner=owner)
                  for i, owner in enumerate(("history", "preservation", "construction"))}
        rows = [dict(offer, status=i, proof=i, event=i, verdict=i) for i, offer in offers.items()]
        pending = {i: (ref, rows[i]) for i, ref in enumerate(("prior", "recovery", "timeout"))}
        first = dict(schema_version=3, previous_consumptions=[rows[0], dict(owner="computation"), rows[2]])
        due = checked_diagnosis_consumptions(first, offers, pending, order, order["timeout"])
        self.assertEqual(set(due), {0, 2})
        self.assertEqual(set(offers), {1})
        self.assertEqual(set(pending), {1})
        later = dict(schema_version=3, previous_consumptions=[rows[1]])
        due = checked_diagnosis_consumptions(later, offers, pending, order, order["recovery"])
        self.assertEqual(due, {1: rows[1]})
        self.assertEqual((offers, pending), ({}, {}))
        with self.assertRaises(ValueError):
            checked_diagnosis_consumptions(later, offers, pending, order, order["recovery"])

    def test_proof_and_request_are_bound_at_publication(self):
        original = dict(id=1, window=2, owner="preservation")
        row = dict(original, status=3, proof=4, event=5, verdict=6)
        order = {0: 0}
        changes = [[dict(row, **{key: -1})] for key in row] + [[], [row, row], None]
        for change in changes:
            with self.subTest(change=change):
                offers, pending = {1: original}, {1: (0, row)}
                with self.assertRaises(ValueError):
                    checked_diagnosis_consumptions(dict(schema_version=3, previous_consumptions=change),
                                                   offers, pending, order, 0)
                self.assertEqual((offers, pending), ({1: original}, {1: (0, row)}))
        with self.assertRaises(ValueError):
            checked_diagnosis_consumptions(dict(schema_version=3, previous_consumptions=[row]),
                                           {1: original}, {1: (0, row)}, order, 1)
        with self.assertRaises(ValueError):
            checked_diagnosis_consumptions(dict(schema_version=3, previous_consumptions=[row]),
                                           {1: dict(original, window=0)}, {1: (0, row)}, order, 0)
        self.assertEqual(checked_diagnosis_consumptions(dict(schema_version=1), {}, {}, order, 0), {})
