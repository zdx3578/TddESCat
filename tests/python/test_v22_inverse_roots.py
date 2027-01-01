import json
from copy import deepcopy
from io import StringIO
from unittest import TestCase

from tests.bench import v22_inverse_roots as review
from tests.bench.v22_inverse_reads import Picture, Reads

CMD = [1, -1, -1]
MIXED = [[1, 0, 1, 2, 0]], [[1, 1, 1, 2, 0]]
QUERY = [[0, 0, 0, 0, 0]]


def frozen(extra=None, repeat=False):
    full, first = Reads(), Reads()
    for data, event, allow in ((MIXED, "a", True), (extra, "aux", False), (MIXED, "b", not repeat)):
        if data:
            example = tuple(map(Picture, data))
            full.observe(CMD, event, *example)
            if allow:
                first.observe(CMD, event, *example)
    return review.before(full, first, CMD, Picture(QUERY), [[3, 1]])


class FirstEvidence(TestCase):
    def test_repeated_evidence_is_not_a_second_teacher(self):
        packet, roots, _, decision = frozen(repeat=True)
        self.assertTrue(packet["answers"][0]["rechecked"])
        self.assertFalse(roots["answers"][0]["rechecked"])
        self.assertEqual(decision, {3: "no_independent_support"})

    def test_extra_offset_matters_even_if_both_answer_the_same_today(self):
        complete, reduced, _, decision = frozen(([[1, 0, 2, 2, 0]], [[1, 1, 2, 2, 0]]))
        self.assertEqual(complete["answers"], reduced["answers"])
        self.assertEqual([v["proofs"][0]["count"] for v in (complete, reduced)], [1, 2])
        self.assertEqual(decision, {3: "additional_offsets"})
        with self.assertRaisesRegex(ValueError, "shrank"):
            review.restrict(reduced, complete)

    def test_full_counterevidence_cannot_be_dropped(self):
        for other in ([[1, 1, 1, 2, 2]], [[1, 0, 1, 2, 0]]):
            complete, reduced, _, decision = frozen((MIXED[0], other))
            self.assertFalse(complete["answers"][0]["rechecked"])
            self.assertIsNone(reduced)
            self.assertFalse(decision)

    def test_unpaid_and_repeated_are_not_gains(self):
        packet, roots, _, decision = frozen(extra=MIXED)
        self.assertEqual(decision, {3: "retained"})
        self.assertEqual([r[0] for r in roots["records"]], ["a", "b"])
        self.assertEqual(len(packet["records"]), 3)
        result = review.payment(dict(facts=[]), decision)
        self.assertEqual((result["unknown"], result["gain"], result["changed"]), (1, 0, 0))
        for actual, tag in enumerate(("gain", "loss", "both_wrong")):
            row = dict(facts=[dict(site=3, actual=actual, values=[0, 1, 0, 0])])
            self.assertEqual(review.payment(row, decision)[tag], 1)
            with self.assertRaisesRegex(ValueError, "unbound"):
                review.payment(dict(facts=row["facts"]*2), decision)

    def test_missing_or_detached_trial(self):
        packet, subset, _, _ = frozen()
        with self.assertRaisesRegex(ValueError, "missing"):
            review.restrict(packet, None)
        for change in (dict(targets=[[4, 1]]), dict(frame="other"), dict(command=[2, -1, -1])):
            with self.assertRaisesRegex(ValueError, "different"):
                review.restrict(packet, dict(subset, **change))

    def test_current_confirmation_is_read_only_after_issuance(self):
        frame = Picture(QUERY)
        prior = Reads().freeze(CMD, frame, [[3, 1]])
        order = [dict(op="start", frame=QUERY), dict(op="issue", command=CMD, targets=[[3, 1]]),
                 dict(op="close", event="a", frame=QUERY, continuous=True)]
        row = dict(group="a", game="g", command=CMD, frame=frame.seal, event="a", packet=prior,
                   boundary="continuous", facts=[], payment="p", separate=True, first=True)
        issued = dict(teachers=[], answer=dict(step=1, command=CMD, verdict=None))
        log = []

        def reveal(items, label):
            for item in items:
                log.append(label)
                yield item

        sink = StringIO()
        review.evaluate(reveal(order, "wire"), reveal([row], "paid"), sink, reveal([issued], "native"))
        self.assertEqual(log, ["wire", "wire", "native", "wire", "paid"])
        self.assertIsNone(json.loads(sink.getvalue())["trial"])
        with self.assertRaisesRegex(ValueError, "teaching sources"):
            review.evaluate(iter(order), iter([row]), StringIO(), iter([dict(issued, teachers=["a"])]))
        bad = deepcopy(row)
        bad["packet"]["seal"] = "forged"
        with self.assertRaisesRegex(ValueError, "baseline"):
            review.evaluate(iter(order), iter([bad]), StringIO())
        with self.assertRaisesRegex(ValueError, "unused"):
            review.evaluate(iter(order), iter([row, row]), StringIO())
