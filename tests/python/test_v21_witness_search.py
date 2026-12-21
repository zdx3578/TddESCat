"""Independent checks of the conflict certificates and alternative separators."""
from copy import deepcopy
from itertools import combinations
import unittest

from scripts.v21_read_routing import search_proof, verify_branches, slot_route


class WitnessSearch(unittest.TestCase):
    def test_substitutable_groups_and_impossible_peer(self):
        options = ((0,), (1,), (3, 5), (4, 7), (2, 6, 7), ())
        for groups in ([], *combinations(options, 2)):
            for negative in (set(), {0, 3}, {2, 4, 5}, set(range(8))):
                good = [m for m in range(8) if all(any(all((s ^ n) & m for n in negative) for s in group)
                                                    for group in groups)]
                minimal = {m for m in good if not any(a != m and a & m == a for a in good)}
                proof = search_proof(groups, negative, minimal)
                verify_branches(sorted(groups), negative, minimal, proof)
                self.assertEqual(proof["checks"], len(proof["branches"])+len(minimal))

    def test_dropping_an_alternative_or_moving_a_rival_is_detected(self):
        groups, forbidden = [(1, 2)], {0}
        cuts = search_proof(groups, forbidden, [1, 2])
        self.assertEqual(cuts["branches"], [dict(mask=0, group=1, against=[0, 0], split=3)])
        for change in (lambda x: x["branches"].pop(),
                       lambda x: x["branches"][0].update(split=1),
                       lambda x: x["branches"][0].update(against=[0]),
                       lambda x: x["branches"][0].update(against=[5, 0]),
                       lambda x: x["branches"].append(x["branches"][0]),
                       lambda x: x.update(checks=1)):
            edited = deepcopy(cuts)
            change(edited)
            with self.assertRaises(ValueError):
                verify_branches(groups, forbidden, {1, 2}, edited)
        with self.assertRaises(ValueError):
            verify_branches(groups, forbidden, {1}, cuts)

    def test_work_receipt_is_independent_of_routing_order(self):
        own = [1, 1, 2, 2, 1, 2, 3, 4]
        neighbour = own[1:]+own[:1]
        old = slot_route("r", own, neighbour, neighbour)
        audited = slot_route("r", own, neighbour, neighbour, certified_search=True)
        receipt = audited.pop("search")
        self.assertEqual(old, audited)
        self.assertGreater(receipt["inspected"], 0)
