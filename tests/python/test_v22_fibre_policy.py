from copy import deepcopy
from types import SimpleNamespace
import unittest

from scripts.v22_fibre_policy import FibreReviewPolicy, profile, reviewed, score
from scripts.v22_generated_methods import MethodReview
from tests.bench.v14_computation_process import digest


def fixture(source="source"):
    reader = dict(groups=[], events=[], teaching=[], dependencies=[])
    live = SimpleNamespace(active={"i": reader})
    calls = [dict(id="i", call=str(i), purpose="reuse", scope=["001", "010"], source=source,
                  answer=v) for i, v in enumerate((0, None, 1))]
    fibre = dict(calls=calls, source="source", reads=[])
    return live, fibre


class FibreUse(unittest.TestCase):
    def test_no_credited_unknown_or_injected_response(self):
        _, raw = fixture()
        calls = raw["calls"]
        paid = [dict(c, status=s, actual=v) for c, s, v in zip(
            calls, ("refuted", "open", "unknown"), (1, None, None), strict=True)]
        frozen = [1, None, 1]
        result = score(frozen, calls, paid)
        self.assertEqual(result["net_generated"], 1)
        self.assertEqual(result["net_original"], 0)
        for rows in (paid[1:], paid[::-1], paid[:2] + [dict(paid[2], status="supported")],
                     [dict(paid[0], actual=True), *paid[1:]]):
            with self.assertRaises(ValueError):
                score(frozen, calls, rows)

    def test_fail_close_and_new_support(self):
        policy = FibreReviewPolicy()
        source = "source"
        live, raw = fixture()
        for i, (reason, actual) in enumerate((("new", 1), ("failed", 0), ("failed", 0),
                                              ("recover", 1), ("failed", 0)), 1):
            before = "e"+str(i-1)
            plan = dict(before=before, sequence=i, command=[1, -1, -1])
            if i == 2:
                live, raw = fixture("child")
            if i == 5:
                live, raw = fixture("next")
            issued = policy.preview(live, plan, raw)
            choice = issued["policy"]
            self.assertEqual(choice["profiles"][0]["reason"], reason)
            pick = 0 if i == 4 else 1
            self.assertEqual(choice["selected"], [pick, None, 1])
            uses = [dict(c, actual=actual if n == 0 else None,
                         status=("supported" if actual == 0 else "refuted") if n == 0 else
                                ("open" if n == 1 else "unknown")) for n, c in enumerate(issued["calls"])]
            paid = dict(uses=uses)
            result = policy.settle(dict(plan, fibre=issued), paid, "e"+str(i), True)
            self.assertEqual(result["net_original"], int(pick == actual)-actual)
            with self.assertRaises(ValueError):
                policy.settle(dict(plan, fibre=issued), paid, "e"+str(i), True)
        later = dict(before="e5", sequence=6, command=[2, -1, -1])
        self.assertEqual(policy.preview(live, later, raw)["policy"]["profiles"][0]["reason"], "new")
        changed = policy.preview(live, dict(later, before="other", command=[1, -1, -1]), raw)
        self.assertEqual(changed["policy"]["profiles"][0]["reason"], "new")
        self.assertEqual(raw["source"], source)

    def test_event_and_member_denominators_both_matter(self):
        records = []
        for i, (wins, losses, expected) in enumerate(((0, 80, "failed"), (1, 0, "unproven"),
                                                      (1, 0, "unproven"), (90, 0, "recover"))):
            batch = dict(sequence=i, event=str(i), source="s", wins=wins, losses=losses, proof="p")
            records.append(batch)
            args = ("s", set(), [], "reuse", i+1)
            self.assertEqual(profile(records, *args)["reason"], expected)
            with self.assertRaises(ValueError):
                profile(records+[batch], *args)
            with self.assertRaises(ValueError):
                profile(records, "s", set(), [], "reuse", i)
        shared = profile(records, "s", set("123"), [], "reuse", 4)
        self.assertEqual(shared["reason"], "failed")
        latest = profile(records, "new", set(), [], "reuse", 4)
        self.assertEqual(latest["reason"], "failed")

    def test_cannot_strip_reseal_or_invent_policy(self):
        for bad in (True, 0, 2, "1"):
            with self.assertRaises(ValueError):
                reviewed(dict(step_review_version=bad))
        self.assertFalse(reviewed(None))
        current = MethodReview(8)
        frame = [[0]*64 for _ in range(64)]
        args = (1, "start", "event", "event", [2, -1, -1], frame, [frame], True)
        decision = {"step_review_version": 1}
        plan, paid = deepcopy(current).simulate(*args, decision)
        legacy, prior = deepcopy(current).simulate(*args)
        self.assertNotIn("policy", legacy["fibre"])
        self.assertNotIn("policy", prior["fibre"])
        self.assertEqual(plan["fibre"]["policy"]["selected"], [])
        self.assertEqual(paid["fibre"]["policy"]["opportunities"], 0)
        resealed = deepcopy(plan)
        del resealed["fibre"]["policy"]
        resealed["seal"] = digest({k: v for k, v in resealed.items() if k != "seal"})
        reduced = deepcopy(paid)
        reduced["fibre"]["policy"]["correct"] = 1
        for issued, result, state in ((legacy, prior, decision), (plan, paid, {}),
                                      (resealed, paid, decision), (plan, reduced, decision)):
            with self.assertRaises(ValueError):
                deepcopy(current).verify(*args, issued, result, state)
        current.verify(*args, plan, paid, decision)
