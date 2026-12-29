"""Freeze both commands, including denied and unserved opportunities."""
import unittest

from tests.bench.v22_purpose_arms import (
    admission, commands, differences, immediate, obligation, terminal,
)


def answer(*frames):
    return dict(frame=list(frames), levels_completed=0, state="NOT_FINISHED", full_reset=False,
                available_actions=[1, 2, 3, 6])


class Comparisons(unittest.TestCase):
    def test_repeated_controls_share_a_single_arm(self):
        a, b, c, d = [6, 1, 0], [6, 1, 2], [1, -1, -1], [2, -1, -1]
        vote = dict(choice=b, original=a, without=b, proposed=c)
        denied = [dict(vote=dict(choice=d), exclude=["r"]), dict(vote=vote, exclude=[])]
        slot, arms = commands(vote, denied, a)
        self.assertEqual(sorted(arms), sorted([a, b, c, d]))
        self.assertEqual(slot["original"], slot["previous"])
        self.assertEqual(slot["candidate"], slot["removed"])
        self.assertNotEqual(slot["candidate"], slot["original"])
        self.assertNotEqual(slot["denied-0"], slot["candidate"])
        slot, arms = commands(dict(vote, choice=None, proposed=None), [], a)
        self.assertIsNone(slot["candidate"])
        self.assertEqual(len(arms), 2)

    def test_legal_common_caller_never_overrides_a_boundary(self):
        first = answer([[1, 1]])
        self.assertEqual(admission(first, first, [2, -1, -1], 2), "eligible")
        self.assertEqual(admission(first, first, [2, -1, -1], 1), "budget")
        self.assertEqual(admission(first, first, [6, 2, 0], 2), "unavailable")
        self.assertEqual(admission(first, dict(first, levels_completed=1), [2, -1, -1], 2), "boundary")
        self.assertEqual(admission(first, None, [2, -1, -1], 2), "divergent")

    def test_authorized_holds_and_recovered_terminal_are_distinct(self):
        start, first, last = answer([[1, 3]]), answer([[2, 4]], [[2, 3]]), answer([[1, 3]])
        goal = dict(kind="prepare", goals=[[0, 0, 2]], output=[[0, 0, 1]], holds=[[1, 0, 3]])
        scope = dict(throughout=[], endpoint=[[0, 0, 1]])
        paid = immediate(start, first, scope, goal)
        self.assertEqual(paid["target"], 1)
        self.assertEqual((paid["throughout"], paid["endpoint"]), (1, 1))
        result = terminal(start, first, last, scope, goal)
        self.assertEqual((result["net"], result["restored"], result["achieved"]), (0, 1, 1))
        self.assertFalse(result["compatible"])
        self.assertEqual(result["recovered"], 1)
        self.assertEqual(len(result["continuous_violations"]), 1)
        self.assertIsNone(terminal(start, first, dict(last, levels_completed=1), scope, goal))

    def test_experiment_has_no_claim_to_a_terminal_goal(self):
        offer = dict(kind="experiment", scope="q", command=[3, -1, -1],
                     effect=dict(phase=0, value=1, members=[[0, 0]], guards=[[1, 0, 2]], id="k"))
        claim = obligation(offer)
        self.assertEqual(claim["consumer"], offer["command"])
        self.assertEqual(claim["reads"], [[1, 0, 2]])
        self.assertEqual(claim["holds"], [])
        self.assertIsNone(terminal(answer([[0, 2]]), answer([[1, 3]]), answer([[0, 2]]), {}, claim))

    def test_unknown_or_unreproduced_does_not_gain_progress(self):
        left, right = dict(a=3, b=False), dict(a=5, b=True)
        self.assertEqual(differences(left, right, ["a", "b"]), dict(a=2, b=1))
        self.assertIsNone(differences(left, None, ["a", "b"]))
        self.assertIsNone(differences(left, dict(b=None), ["b"]))


if __name__ == "__main__":
    unittest.main()
