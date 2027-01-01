from unittest import TestCase

from tests.bench.v22_inverse_reads import Picture
from tests.bench.v22_site_trials import Questions, digest, payment, schedule


class QuestionsBeforeDispatch(TestCase):
    def test_active_question_needs_two_consistent_distinct_families(self):
        q = Questions()
        pairs = [[2, 1]]
        cmd = [6, 1, 2]
        a, b, ask = map(Picture, ([[1, 0, 1, 2, 0]], [[1, 1, 1, 2, 0]], [[0, 0, 0, 0, 0]]))
        q.observe(cmd, a, pairs, "a", b)
        q.observe([6, 2, 1], a, pairs, "b", b)
        self.assertFalse(list(q.offers(ask)))
        q.observe(cmd, a, [], "c", b)
        answer, = list(q.offers(ask))
        self.assertEqual(answer["teachers"], ["a", "c"])
        self.assertEqual(answer["positive"], 1)
        self.assertEqual(answer["command"], cmd)
        self.assertIn([2, 1, 0, 1], answer["predictions"])
        self.assertEqual(answer["unsupported"], 3)
        self.assertFalse(list(q.offers(a)))
        q.observe(cmd, ask, pairs, "d", ask)
        self.assertFalse(list(q.offers(ask)))  # Same site demands two answers.
        self.assertEqual(answer["teachers"], ["a", "c"])

    def test_no_previous_request_no_question(self):
        q = Questions()
        a, b, ask = map(Picture, ([[1, 0, 1, 2, 0]], [[1, 1, 1, 2, 0]], [[0, 0, 0, 0, 0]]))
        for e in ["a", "b"]:
            q.observe([3, -1, -1], a, [], e, b)
        self.assertFalse(list(q.offers(ask)))
        with self.assertRaises(ValueError):
            q.observe([7, -1, -1], a, [[2, 1]], "c", b)
        with self.assertRaises(ValueError):
            q.observe([3, 1, 5], a, [[2, 1]], "c", b)

    def test_identical_images_different_prefixes_and_clicks(self):
        a = dict(command=[6, 3, 5], frame="f", game="g", prefix="s")
        b = dict(a, prefix="t")
        c = dict(a, command=[6, 5, 3])
        trials, count = schedule([a, a, b, c], set())
        self.assertEqual([r["first"] for r in trials], [True, False, True])
        self.assertEqual(count["inputs"], 2)
        self.assertEqual(count["repeat_prefix"], 1)
        later, count = schedule([a, b, c], {("f", 6, 3, 5)})
        self.assertEqual(len(later), 1)
        self.assertEqual(later[0]["command"], [6, 5, 3])
        self.assertEqual(count["seen_input"], 2)

    def test_every_disagreement_and_third_colour_paid_once(self):
        cmd = [2, -1, -1]
        pair = dict(command=cmd, prior=0, target=1, unsupported=2, outside=0, ambiguous=1, positive=2,
                    predictions=[[1, 0, 1, 1], [2, 0, 1, 0], [3, 1, 0, 1], [4, 0, 0, 1]])
        entry = dict(command=cmd, roles=[pair])
        reply = dict(frame=[[[1, 0, 2, 0]]])
        proof = dict(status="aligned", receipt=digest(reply))
        k, reports = payment(entry, proof, reply)
        self.assertEqual([k[m] for m in ("fixed", "relative", "neither", "agreement_correct", "mixed")],
                         [1, 1, 1, 1, 1])
        self.assertEqual([r["result"] for r in reports], ["relative", "fixed", "neither"])
        self.assertEqual(k["requested_relative"], 1)
        self.assertEqual(k["other_fixed"], 1)
        self.assertEqual(k["positions"], 4)
        for status in ("boundary", "divergent"):
            c, records = payment(entry, dict(status=status), None)
            self.assertFalse(records)
            self.assertEqual(c["positions"], 0)
        with self.assertRaises(ValueError):
            payment(entry, proof, dict(frame=[[[0, 1, 1, 1]]]))
        with self.assertRaises(ValueError):
            payment(dict(entry, roles=[pair, pair]), proof, reply)
