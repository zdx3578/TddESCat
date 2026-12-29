"""Historical role transfer. Never credit a missing or partially right object."""
from copy import deepcopy
import unittest

from scripts.v22_transfer_scope import resolve, apply, learn, audit, measure


SHAPE = ((0, 0, 7), (1, 0, 7))


def board(top, bottom):
    return [[0, top, 0, 0], [0, 7, 7, 0], [0, 0, bottom, 0]]


def fit(rows):
    return resolve(SHAPE, [(str(i), i, 1, 1, tuple(v)) for i, (_, _, v) in enumerate(rows)],
                   [board(a, b) for a, b, _ in rows])


class TransferScope(unittest.TestCase):
    def test_no_context_read_before_first_failure(self):
        proof = fit([(0, 2, [3, 2]), (1, 1, [3, 2])])
        self.assertEqual((proof["status"], proof["radius"], proof["ports"], proof["keys"]),
                         ("constant", 0, [], [[]]))
        self.assertEqual(apply(proof, board(6, 6), (1, 1))["value"], [3, 2])

    def test_substitutes_and_disagreeing_alternatives(self):
        proof = fit([(0, 0, [3, 2]), (1, 1, [3, 3])])
        self.assertEqual((proof["radius"], proof["ports"], proof["keys"]), (1, [[0, -1], [1, 1]], [[1], [2]]))
        self.assertEqual(proof["deletions"], [[[1, 1, 2]], [[2, 1, 2]]])
        self.assertEqual(apply(proof, board(0, 1), (1, 1))["status"], "disagreement")
        self.assertEqual(apply(proof, board(2, 2), (1, 1))["status"], "unbound")
        self.assertEqual(apply(proof, board(1, 1), (1, 1), exclude={1})["value"], [3, 3])
        self.assertEqual(apply(proof, board(1, 1), (1, 1), exclude={1, 2})["status"], "unbound")

    def test_joint_required_and_inseparable(self):
        rows = [(a, b, [a ^ b, a ^ b]) for a in (0, 1) for b in (0, 1)]
        proof = fit(rows)
        self.assertEqual(proof["keys"], [[1, 2]])
        for a, b, value in rows:
            self.assertEqual(apply(proof, board(a, b), (1, 1))["value"], value)
        self.assertIsNone(apply(proof, board(1, 0), (1, 1), exclude={2})["value"])
        proof = fit([(0, 0, [3, 2]), (0, 0, [3, 3])])
        self.assertEqual(proof["status"], "inseparable")
        self.assertIsNone(apply(proof, board(0, 0), (1, 1))["value"])

    def test_conditional_expansion_and_absent_input(self):
        a, b = board(0, 0), board(0, 0)
        b[0][0] = 5
        proof = resolve(SHAPE, [("x", 0, 1, 1, (2, 2)), ("y", 1, 1, 1, (4, 4))], [a, b])
        self.assertEqual((proof["radius"], proof["ports"]), (2, [[-1, -1]]))
        self.assertIsNone(apply(proof, b, (0, 0))["value"])

    def test_duplicate_panel_and_unrequested_columns_rejected(self):
        panel = dict(frame=board(0, 0), arms=[dict(command=[6, 1, 1], frames=[board(1, 1)])])
        with self.assertRaisesRegex(Exception, "repeated|duplicate"):
            learn([panel, deepcopy(panel)])
        with self.assertRaisesRegex(Exception, "unexpected"):
            learn([dict(**panel, answers=[[2, 2]])])
        with self.assertRaisesRegex(Exception, "unexpected"):
            audit({}, {}, dict(frame=[], commands=[], menu=[], answers=[]))

    def test_holds_do_not_count_as_corrections(self):
        q = dict(command=[6, 1, 1], members=[[1, 1], [2, 1]], before=[3, 3], new=True, model=1)
        a, b = [dict(**q, after=value) for value in (None, [7, 7])]
        result = measure([a, b], {(6, 1, 1): board(0, 0)})
        self.assertEqual((result["total"], result["held"], result["recovered"], result["regressed"]), (2, 1, 1, 0))
        result = measure([dict(b, after=[7, 3]), dict(a, before=[7, 7], after=[3, 7])],
                         {(6, 1, 1): board(0, 0)})
        self.assertEqual((result["recovered"], result["regressed"]), (0, 1))
        self.assertEqual(measure([b], {(6, 1, 1): None})["unknown"], 1)

    def test_recompute_raw_roles_and_reject_role_or_proof_substitution(self):
        from scripts.v22_transfer_scope import predict, digest, ablate, grouped

        panel = dict(frame=[[0, 7, 7, 0, 3, 7, 7, 3]], arms=[
            dict(command=[6, 1, 0], frames=[[[0, 2, 2, 0, 3, 7, 7, 3]]]),
            dict(command=[6, 5, 0], frames=[[[0, 7, 7, 0, 3, 4, 4, 3]]])])
        request = dict(frame=[[0, 0, 7, 7, 0, 0]], menu=[6], commands=[[6, 2, 0]])
        models, rules = learn([panel])
        claims = predict(models, rules, request)
        self.assertEqual((len(claims), claims[0]["before"], claims[0]["after"]), (1, None, [2, 2]))
        issued = dict(rules=rules, models=list(map(digest, models)), claims=claims)
        self.assertEqual(audit([panel], issued, request), claims)
        replies = {(6, 2, 0): [[0, 0, 2, 2, 0, 0]]}
        counts = ablate(issued, request, replies)["counts"]
        self.assertEqual((counts["removed"], counts["substituted"], counts["all_lost"]), (2, 2, 1))
        missing = deepcopy(issued)
        missing["rules"][0]["proof"]["keys"].pop()
        self.assertRaisesRegex(ValueError, "proof", audit, [panel], missing, request)
        changed = deepcopy(issued)
        changed["claims"][0]["members"].reverse()
        self.assertRaisesRegex(ValueError, "application", audit, [panel], changed, request)
        combined = grouped([*claims, dict(claims[0], model=2)], replies)
        self.assertEqual((combined["combined"]["total"], combined["distinct"], combined["novel"]["total"]), (2, 1, 1))
        mixed = grouped([*claims, dict(claims[0], model=2, before=[4, 4])], replies)
        self.assertEqual((mixed["mixed"], mixed["agreed"]["total"]), (1, 0))

    def test_holdout_relearns_shapes_without_any_copy_of_the_complete_command(self):
        from scripts.v22_transfer_scope import folds, held_scores
        panels = [dict(frame=board(0, 0), arms=[
            dict(command=[6, x, y], frames=[board(x, y)]) for x in range(4) for y in range(3)]) for _ in range(2)]
        request = dict(frame=board(0, 0), menu=[6], commands=[[6, 1, 1], [6, 2, 1], [6, 3, 1]])
        held = []
        for _, active, train, test in folds(panels, request, 5):
            self.assertEqual(active, [1, 2])
            for sample in train:
                self.assertTrue(all(a["command"] not in test["commands"] for a in sample["arms"]))
            held.extend(test["commands"])
        self.assertCountEqual(held, request["commands"])
        c = dict(command=[6, 1, 1], members=[[1, 1], [2, 1]], before=[3, 3], after=[7, 7], new=True, model=1)
        report = held_scores([c, dict(c, command=[6, 2, 1])], [c], {(6, 1, 1): board(0, 0)})
        self.assertEqual((report["intersect"], report["not_issued"], report["additional"]), (1, 1, 0))
