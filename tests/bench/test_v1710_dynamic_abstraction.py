import copy
import unittest

from scripts.v14_public_validation import checked_future_abstraction


class FutureAbstractionTest(unittest.TestCase):
    def test_frozen_model_path_requires_both_readers_and_a_legal_prefix(self):
        prior = {"available_actions": [6]}
        prepare = dict(action=[6, 2, 3], left=1, right=2, left_successor=3, right_successor=4,
                       left_output=["prepared"], right_output=["prepared"], left_reads=["a"], right_reads=["b"])
        observe = dict(action=[6, 4, 5], left=3, right=4, left_successor=5, right_successor=6,
                       left_output=["on"], right_output=["off"], left_reads=["c"], right_reads=["d"])
        future = dict(steps=[prepare, observe], distinction=dict(kind="output", label=[6, 4, 5],
                                                               left=["on"], right=["off"]),
                      reads=["a", "b", "c", "d"], versions={ref: "v1" for ref in "abcd"},
                      qualification="declared_model")
        gap = dict(state=1, other=2, action=None, query=dict(future=future))
        checked_future_abstraction(gap, prior)
        checked_future_abstraction(dict(gap, state=2, other=1), prior)
        for replacement, message in (
            (dict(right=1), "predecessor"),
            (dict(action=[6, 64, 3]), "legal command"),
            (dict(action=[4, -1, -1]), "public menu"),
            (dict(left_output=["immediate"]), "known public distinction"),
            (dict(right_reads=[]), "scoped dependencies"),
        ):
            altered = copy.deepcopy(gap)
            altered["query"]["future"]["steps"][0].update(replacement)
            with self.assertRaisesRegex(ValueError, message):
                checked_future_abstraction(altered, prior)
        altered = copy.deepcopy(gap)
        altered["query"]["future"]["distinction"]["left"] = ["different"]
        with self.assertRaisesRegex(ValueError, "terminal public distinction"):
            checked_future_abstraction(altered, prior)
        altered = copy.deepcopy(gap)
        altered["query"]["future"]["steps"][1]["right_output"] = ["on", "off"]
        with self.assertRaisesRegex(ValueError, "one known output"):
            checked_future_abstraction(altered, prior)


if __name__ == "__main__":
    unittest.main()
