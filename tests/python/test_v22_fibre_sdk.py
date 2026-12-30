import unittest

from scripts.v22_generated_methods import MethodReview
from scripts.v22_operational import digest
from tests.bench.v22_fibre_sdk import (
    WINDOW, Ledger, agenda, authority, census, enrollment, followup, seed, stop, strict,
)


class Prospective(unittest.TestCase):
    def test_receipts_precede_reconstruction(self):
        proof = seed()
        teachers = proof["teachers"]
        sequence = proof["through"]
        install = MethodReview(8).fibre.install
        self.assertRaises(ValueError, install, teachers, sequence-1)
        self.assertRaises(ValueError, install, teachers[:1]*2, sequence)
        self.assertEqual(install(teachers, sequence), proof["source"])
        self.assertEqual(proof["source"]["term"], [1, "0011", False, True])

    def test_two_trajectories_only(self):
        split = enrollment(seed()["source"]["id"])
        self.assertEqual(len(split["develop"]), 2)
        self.assertEqual(len(split["validate"]), 12)
        self.assertEqual(len(split["excluded"]), 11)
        self.assertEqual(len({g for games in split.values() for g in games}), 25)
        self.assertTrue(set(split["develop"]).isdisjoint(split["validate"]))

    def test_full_menu_and_history(self):
        frame = [[2, 1]]
        history = {digest((frame, [1, -1, -1]))}
        candidates = [1, 2, 4, 6, 7]
        result = agenda("term", "game", 2, [4, -1, -1], frame, candidates, history)
        self.assertEqual(result["selected"], [2, -1, -1])
        self.assertEqual(len(result["proposals"]), 5)
        self.assertEqual(result, agenda("term", "game", 2, [4, -1, -1], frame, candidates[::-1], history))
        self.assertEqual(agenda("m", "g", 3, [4], frame, [4, 6], history)["selected"], None)
        self.assertEqual(agenda("m", "g", 3, [4], frame, [1, 4], history)["selected"], [1, -1, -1])
        for actions in ([1, 1], [9], [True]):
            with self.assertRaises(ValueError):
                agenda("m", "g", 3, [4], frame, actions, history)

    def test_separate_member_and_group_budgets(self):
        children = {"z": dict(sequence=18, parent="p", proofs=[]),
                    "p": dict(sequence=13, parent="root", proofs=[{}])}
        v = dict(event="event", sequence=19, source="z")
        self.assertTrue(followup(v, children))
        self.assertFalse(followup(dict(v, source="root"), children))
        self.assertFalse(followup(dict(v, sequence=18), children))
        payments = {v["event"] for _ in range(12)}
        self.assertIsNone(stop(WINDOW - 1, 0, payments))
        self.assertEqual(stop(WINDOW, 0, payments), "no_signed_calls")
        self.assertIsNone(stop(WINDOW, 1, payments))
        self.assertEqual(stop(WINDOW, 1, set(range(4))), "four_independent_returns")
        self.assertEqual(stop(50, 1, payments), "budget")
        with self.assertRaises(ValueError):
            followup(dict(v, source="cycle"), {"cycle": dict(sequence=13, parent="cycle", proofs=[])})

    def test_repetition_is_ineligible(self):
        flags = dict(new_input=True, new_request=True, necessary=True)
        self.assertTrue(strict(dict(categories=flags)))
        for name in flags:
            self.assertFalse(strict(dict(categories=flags | {name: False})))

    def test_unanswered_earlier_issue_disqualifies_same_request(self):
        ledger = Ledger()
        old = dict(id="reader", member=12)
        ledger.record([old], [], {})
        fields = dict(event="e", source="p", sequence=5, controls={"cached": 1}, expected=0,
                      status="refuted", categories=dict(necessary=True, new_input=True,
                                                      new_request=True, new_shape=True, no_column=True))
        child = {"p": dict(parent="r", sequence=4, proofs=[{}])}
        calls = [dict(old, member=j) for j in range(12, 15)]
        ledger.record(calls, [entry | fields for entry in calls], child)
        self.assertEqual(ledger.counts["after_binary_refuted"], 3)
        self.assertEqual(ledger.counts["first_pair_refuted"], 2)
        self.assertEqual(len(ledger.groups["first_diagram_refuted"]), 1)
        self.assertEqual(len(ledger.returns), 1)

    def test_no_review_or_unsigned_branch_can_dispatch(self):
        for mode in ("inspect", "review_develop", "review_validate", "review", "unexpected"):
            with self.assertRaises(ValueError):
                authority(mode, "bundle", "seal")
        for mode in ("develop", "validate"):
            authority(mode, "bundle", "seal")
            with self.assertRaises(ValueError):
                authority(mode, "bundle", None)
            with self.assertRaises(ValueError):
                authority(mode, None, "seal")

    def test_preserve_no_opportunity_and_losses(self):
        def fake(**fields):
            return dict(counts=fields, comparisons={"cached": {"loss": 4}}, independent={})
        x = census({"a": fake(supported=2, retained=3, independent=1), "b": fake(commands=5)})
        self.assertEqual(x["all"]["counts"]["no_call"], 1)
        self.assertEqual(x["all"]["comparisons"]["cached"]["loss"], 8)
        self.assertEqual(x["without_largest"]["games"], ["b"])
