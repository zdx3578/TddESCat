"""A replacement's diagnostic command never inherits payment from the original task."""
import unittest

from scripts.v22_generated_routes import use_key
from scripts.v22_operational import digest
from tests.bench.v22_purpose_influence import probe


def reply(v):
    return dict(frame=[[[v, 3]]], state="NOT_FINISHED", full_reset=False, levels_completed=0,
                available_actions=[1, 2, 3, 4])


def fixture():
    command = [1, -1, -1]
    arm = dict(key="first", action=command)
    task = dict(key="second", action=command)
    effect = dict(members=[[0, 0]], guards=[], phase=0, prior=2, value=5)
    source = dict(effect=effect, command=command, key=use_key(command, effect), candidate=True)
    responses = dict(first=(dict(sha256="front"), reply(5)), second=(dict(sha256="last"), reply(2)))
    claim = dict(reason="eligible", caller=command, initial=digest(reply(5)["frame"][-1]),
                 updated=digest(reply(5)["frame"][-1]))
    return source, arm, task, responses, claim


class Influence(unittest.TestCase):
    def test_separate_candidate_counterpart_and_missing_payment(self):
        source, arm, task, responses, claim = fixture()

        def bind(target):
            return probe(target, arm, task, claim, responses, [], reply(2), "seed")

        original = bind(source)
        self.assertTrue(original["same_opening"])
        self.assertEqual(original["reading"]["status"], "missing_input")
        self.assertIsNone(original["reading"]["confirmation"])
        arm["action"] = [3, -1, -1]
        self.assertFalse(bind(source)["same_opening"])
        with self.assertRaises(ValueError):
            bind(dict(source, candidate=False))
        claim["updated"] = "changed"
        with self.assertRaises(ValueError):
            bind(source)
        claim["reason"] = "unavailable"
        with self.assertRaises(ValueError):
            bind(source)
        del responses["second"]
        self.assertIsNone(bind(source)["reading"])

    def test_reject_unrelated_caller_or_response(self):
        source, arm, task, responses, claim = fixture()
        with self.assertRaises(ValueError):
            probe(source, arm, dict(task, action=[2, -1, -1]), claim, responses, [], reply(2), "seed")
        with self.assertRaises(ValueError):
            probe(source, arm, task, claim, dict(responses, second=(dict(sha256="front"), reply(3))),
                  [], reply(2), "seed")


if __name__ == "__main__":
    unittest.main()
