"""One public receipt may have many competing explanations and many previous readers."""
from copy import deepcopy
from unittest import TestCase

from scripts.v14_public_validation import PublicPortReads
from scripts.v18_rebound_preparation import rebound_goal
from tests.bench.v14_computation_process import response_context
from tests.bench.v21_port_reads import compare


class PortReads(TestCase):
    def setUp(self):
        self.prior, self.after = [[1, 1, 0, 0]], [[0, 0, 1, 1]]
        self.query = dict(channel="translation-object", holds=True, value=[2, 0], operand=[[0, 0, 1], [1, 0, 1]])
        self.row = dict(observable=True, raw_value=[2, 0], status="supported")

    def test_support_is_shared_but_judgments_are_separate(self):
        pair = PublicPortReads(self.prior, self.after)
        q, row = self.query, self.row
        first = pair.read(q, row)
        first["support"].clear()
        first["template"].pop()
        rival = dict(deepcopy(q), holds=False, operand=q["operand"][::-1])
        self.assertEqual(pair.read(rival, dict(row, status="refuted")),
                         dict(support=[(0, 0, 1), (1, 0, 1)], template=[(0, 0, 1), (1, 0, 1)]))
        with self.assertRaisesRegex(ValueError, "agreement"):
            pair.read(rival, row)
        self.assertEqual((pair.requested, pair.expanded), (3, 1))
        self.assertIsNone(pair.read(q, dict(row, observable=False)))
        self.assertIsNone(pair.read(q, dict(row, raw_value=[-1, 0])))
        self.assertIsNone(pair.read(dict(q, operand=q["operand"][:1]), row))
        self.assertEqual((pair.requested, pair.expanded, len(pair.supports)), (5, 3, 1))
        with self.assertRaises(ValueError):
            pair.read(dict(q, operand=[[False, 0, 1], [1, 0, 1]]), row)
        with self.assertRaises(ValueError):
            pair.read(q, dict(row, raw_value=[2, False]))
        self.assertIsNone(PublicPortReads(self.prior, self.prior).read(q, row))

    def test_coexisting_old_or_target_is_ambiguous(self):
        q = dict(self.query, value=[3, 0])
        row = dict(self.row, raw_value=[3, 0])
        both = [[1, 1, 0, 1, 1]]
        self.assertIsNone(PublicPortReads([[1, 1, 0, 0, 0]], both).read(q, row))
        self.assertIsNone(PublicPortReads(both, [[0, 0, 0, 1, 1]]).read(q, row))
        self.assertIsNone(PublicPortReads([[1, 1, 0, 0, 0]], [[0, 0, 1, 1, 1]]).read(q, row))

    def test_color_witnesses(self):
        q = dict(self.query, channel="pigment", value=3)
        row = dict(self.row, raw_value=3)
        pairs = [(q, row), (dict(q, value=1), dict(row, status="refuted"))]
        r = compare(self.prior, [[3, 3, 0, 0]], pairs)
        self.assertEqual((r["requested"], r["expanded"], r["complete"], r["expanded_cells"]), (2, 1, 2, 2))


class ReboundBoundaries(TestCase):
    def test_only_endpoints_need_full_checks_and_every_intermediate_boundary_counts(self):
        # Empty candidates stop immediately after the ancestry walk. Distinguish
        # an early rejection from a complete walk by the reads of the source.
        receipts, checks = {}, {}
        for i, action in enumerate([0, 1, 2, 3, 1, 1, 3]):
            receipts[i] = (dict(sequence=i, action=dict(id=action), before_ref=i-1),
                           dict(levels_completed=0, state="NOT_FINISHED", frame=[[[i]]],
                                game_id="g", guid="t", available_actions=[1, 2, 3]))
            checks[i] = dict(evidence=dict(complete=True, effects=[], public_delta=[]),
                             public_relation_feedback=dict(attempt=1, confirmation_group=i, fact_flow=dict(inputs=[])))
        event, prior = receipts[6][0], receipts[5][1]
        trial = dict(writer=2, consumer=3, writer_event=2, consumer_event=3, before=5, consumer_before=2,
                     history_width=1, history_receipts=False, source_event=1, reads=[1, 2, 3, 5], candidates=[],
                     isolated=False, paired_scope="confounded_rebinding", source_context=response_context(receipts[1][1]),
                     comparison_context=response_context(prior))
        offer = dict(action=dict(id=3), subject=[None] * 4 + [trial])
        access = dict(visits={}, receipt=receipts.__getitem__, decision_at=lambda _: {})
        boundaries = {i: (1, False) for i in range(1, 6)}
        calls = []

        def lookup(i):
            calls.append(i)
            return checks[i]

        def run(table):
            calls.clear()
            self.assertIsNone(rebound_goal(offer, event, prior, {}, access, lookup, set(), boundaries=table))
            return calls.copy()

        self.assertEqual(run(None), [2, 3, 5, 4, 3, 2, 1])
        self.assertEqual(run(boundaries), [2, 3])
        del boundaries[1]
        with self.assertRaises(KeyError):
            run(boundaries)
        for cut in [(1, True), (2, False)]:
            boundaries[4] = cut
            self.assertEqual(run(boundaries), [2, 3])
            checks[4]["public_relation_feedback"]["attempt"] = cut[0]
            checks[4]["evidence"]["public_delta"] = ["object_boundary"] if cut[1] else []
            self.assertEqual(run(None), [2, 3, 5, 4])
