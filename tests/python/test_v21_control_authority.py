"""Independent negative controls for contact eligibility, tied origins and service accounting."""

import copy
import unittest

from tests.bench import v21_control_authority_check as check
from tests.bench import v21_control_authority_diagrams as diagrams
from tests.bench import v21_control_authority_grade as grade
from tests.bench.v21_control_protocol import Forecast
from tests.bench.v21_target_control_terms import Goal
from tests.python.test_v21_control_extensions import balanced


def empty():
    return Forecast("unknown", frozenset(), frozenset())


def certificate():
    return dict(version=2, versions=["G", "C", "F"], covers=[], bindings=[], equalizers=[])


class Authority(unittest.TestCase):
    def test_unobserved_contact_is_unknown(self):
        frame = dict(command=[6, 1, 2])
        self.assertEqual(grade.score(None, frame, {}, {}, None, None)["status"], "unmeasured")
        self.assertEqual(grade.score(None, frame, {(6, 1, 2): None}, {}, None, None)["status"], "missing")

    def test_scope_and_evidence_are_jointly_required(self):
        q = dict(commands=[[6, 3, 0]])
        point = dict(command=[6, 2, 0], direct=[8], aligned=[])
        scope = dict(at_probe=False, representative=(6, 0, 0), area=7)
        row = dict(mode="unregistered", status="unbound_point", command=point["command"],
                   area=7, representative=[6, 0, 0], direct=["8"], aligned=[], offers=[])
        check.authorization(q, point, row, scope)
        for fault in (dict(mode="representative"), dict(model="grant"), dict(direct=["9"]), dict(area=4),
                      dict(offers=["unavailable"]), dict(representative=[6, 2, 0])):
            self.assertRaises(ValueError, check.authorization, q, point, row | fault, scope)

    def test_all_donors_and_all_edges(self):
        frame = bytes([9, 9, 11, 11, 4, 7])
        g = Goal("fixed", {0: (9, 11), 2: (11, 9)})
        d = diagrams.Diagrams()
        status, proof, expected = diagrams.origin(balanced(), frame, 6, g, empty(), d)
        self.assertEqual(status, "verified")
        self.assertEqual(len(expected.edits), 4)
        self.assertEqual(proof["edges"], 8)
        native = certificate()
        receipt = {k: proof[k] for k in ("move", "left", "right", "edges")}
        native["bindings"] = [dict(receipt, classes=[2, 2, 1, 1], agreement=[1, 2, 3, 4], uses=1)]
        self.assertEqual(d.compare(native)["edges"], 8)
        for field, value in (("agreement", [1, 1, 3, 4]), ("classes", [2, 1, 1, 2]), ("edges", 4),
                             ("move", [4, 3, 1, 2]), ("uses", 2)):
            bad = copy.deepcopy(native)
            bad["bindings"][0][field] = value
            self.assertRaises(ValueError, d.compare, bad)

    def test_held_support_and_incomplete_origins(self):
        g = Goal("fixed", {0: (9, 11), 2: (11, 9)})
        d = diagrams.Diagrams()
        conflict = Forecast("unknown", frozenset(), frozenset({(1, 0, 9, 9)}))
        result = diagrams.origin(balanced(), bytes([9, 9, 11, 11, 4, 7]), 6, g, conflict, d)
        self.assertEqual(result[0], "incompatible")
        result = diagrams.origin(balanced(), bytes([9, 10, 11, 11, 4, 7]), 6, g, empty(), d)
        self.assertEqual(result[0], "incomplete")
        self.assertEqual(d.bindings, [])

    def test_unknown_is_not_a_miss_and_weights_are_retained(self):
        d = diagrams.Diagrams()
        target = [(0, 0, 7, 6), (1, 0, 7, 6), (2, 0, 7, 0)]
        predicted = Forecast("write", frozenset(target[:2]), frozenset())
        for _ in range(2):
            self.assertEqual(d.votes(predicted, target), (True, True, None))
        data = certificate()
        data["equalizers"] = [dict(basis=[[6, 6]], selected=[1], weights=[4], uses=2)]
        self.assertEqual(d.compare(data)["member_pairs"], 4)
        data["equalizers"][0]["weights"][0] -= 1
        self.assertRaises(ValueError, d.compare, data)

    def test_arms_keep_the_original_comparator_and_do_not_impute_a_proposal(self):
        view = dict(plan=dict(current=None, origins=dict(reading="supplement")), incumbent=None)
        extra = dict(plan=dict(current=None, origins=None), incumbent=dict(reading="incumbent"))
        names = grade.nominees(dict(views=dict(level=view, segment=extra)))
        self.assertIsNone(names["retained"])
        self.assertIsNone(names["level.current"])
        self.assertIsNone(names["segment.origins"])
        self.assertEqual(names["level.origins"], "supplement")
        self.assertEqual(names["segment.combined"], names["segment.original"])
        self.assertEqual(names["segment.original"], "incumbent")

    def test_priority_is_deterministic_and_does_not_use_outcomes(self):
        shape = dict(mode="representative", direct=["1"], aligned=[], model="digest",
                     offers=[dict(kind="current", proof=None)])
        rows = [dict(shape, command=[6, x, 4], representative=[6, x, 4]) for x in (5, 3, 4)]
        self.assertEqual(check.choose(rows, False), check.choose(list(reversed(rows)), False))
        self.assertEqual(check.choose(rows, False)["command"], [6, 3, 4])
        rows[2]["offers"] = [dict(kind="origins", proof=dict(sources=["1", "2"]))]
        self.assertNotEqual(check.choose(rows, False), check.choose(rows, True))
        self.assertEqual(check.choose(rows, True)["command"], [6, 4, 4])


if __name__ == "__main__":
    unittest.main()
