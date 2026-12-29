"""核同一仲裁机会只替换一个提案，不给落选候选新增票。"""
from unittest import TestCase

from tests.bench.v22_generated_utility import transplant


def candidate(name, action):
    return dict(question=name, action=dict(id=action), ready=True,
                generated_probe=dict(fresh=True, kind="experiment"))


class Study(TestCase):
    def test_a_question_excluded_in_the_original_round_does_not_get_a_vote(self):
        p, q = candidate("old", 1), candidate("fresh", 2)
        base = dict(question="other", ready=True, action=dict(id=3))
        state = dict(candidates=[p, base], ready=["other"], ranking_ready=["other"])
        moved = transplant(state, p, q)
        self.assertEqual(moved["candidates"], [q, base])
        self.assertEqual(moved["ranking_ready"], ["other"])
        self.assertEqual(state["candidates"][0], p)
        active = dict(state, ready=["old", "other"], ranking_ready=["old", "other"])
        self.assertEqual(transplant(active, p, q)["ranking_ready"], ["fresh", "other"])

    def test_lost_baseline_competitor_or_duplicate_identity_is_rejected(self):
        p, q = candidate("old", 1), candidate("fresh", 2)
        base = dict(question="other", ready=True, action=dict(id=3))
        state = dict(candidates=[p, base], ready=["old"], ranking_ready=["old"])
        for original, rival in ((q, p), (p, dict(q, question="other")), (p, dict(q, ready=False)),
                                (p, dict(q, generated_probe=dict(fresh=False)))):
            with self.assertRaises(ValueError):
                transplant(state, original, rival)
