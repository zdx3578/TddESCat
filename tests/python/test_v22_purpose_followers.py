"""An issued effect, a paid experiment and a comparable follow-up are separate claims."""
import unittest

from scripts.v22_generated_routes import use_key
from tests.bench.v22_purpose_followers import admission, separation, settlement, tally, progression


def fixture():
    action = [2, -1, -1]
    effect = dict(members=[[1, 0], [2, 0]], guards=[], prior=1, value=3, id="g", phase=0, sources=["prior"])
    key = use_key(action, effect)
    claim = dict(command=action, effect=effect, kind="experiment", trial=dict(key=key, command=action, id="g"))
    row = dict(event="opening", step=3, command=action, served=True, boundary="continuous",
               keys=[key], group="A", issue="q", prefix="p", segment=1)
    return claim, row


class Followers(unittest.TestCase):
    def test_replacement_can_never_inherit_historical_payment(self):
        claim, row = fixture()
        self.assertEqual(admission(claim, row, candidate=True)["service"], "same_command_only")
        self.assertEqual(admission(claim, row, candidate=False)["service"], "served")
        self.assertEqual(admission(claim, dict(row, served=False), candidate=False)["service"], "same_command_only")
        self.assertEqual(admission(claim, dict(row, keys=[]), candidate=False)["service"], "unobserved")
        with self.assertRaises(ValueError):
            admission(claim, dict(row, command=[2, 1, 3]), candidate=False)
        with self.assertRaises(ValueError):
            admission(dict(claim, effect=dict(claim["effect"], members=[[1, 0]])), row, candidate=False)

    def test_trust_neither_a_reuse_record_nor_a_command_collision(self):
        claim, row = fixture()
        source = admission(claim, row, candidate=False)
        key = source["key"]
        later = dict(event="later", command=row["command"], keys=[key], checks={
            key: dict(key=key, value=4, observed=[4, 4], members=claim["effect"]["members"])})
        record = dict(event="later", opened="opening", key=key, old=3, current=4, prior=2, actual=0, avoided=2)
        self.assertEqual(settlement(source, later, record), record)
        with self.assertRaises(ValueError):
            settlement(source, later, dict(record, avoided=1))
        with self.assertRaises(ValueError):
            settlement(source, dict(later, command=[3, -1, -1]), record)
        with self.assertRaises(ValueError):
            settlement(source, later, None)

    def test_missing_group_is_not_external_evidence(self):
        groups = {"e0": None, "e1": "A", "e2": "B", "e3": "B"}
        self.assertEqual(separation(groups, ["e1", "e2"], "e3"), "shared")
        self.assertEqual(separation(groups, ["e0", "e1"], "e3"), "unknown")
        self.assertEqual(separation(groups, [], "e3"), "unknown")
        self.assertEqual(separation(groups, ["e1"], "e3"), "distinct")
        self.assertEqual(separation(groups, ["e1"], "e0"), "unknown")

    def test_repeated_payment_is_counted_once_per_comparison(self):
        trial = dict(retired=["a", "b"], output="x", loss=dict(all=dict(avoided=5, changed=5)))
        first = dict(event="p", record=dict(together=trial, output="y", actual="z"))
        self.assertEqual(tally([first, first]), dict(readers=1, links=2, avoided=5, changed=5))
        with self.assertRaises(ValueError):
            tally([first, dict(first, record=dict(first["record"], output="other"))])


    def test_distinct_recipient_does_not_cure_a_shared_original_receipt(self):
        groups = {"prior": "A", "opening": "A", "recipient": "B", "other": "C"}
        path = progression(groups, ["prior"], "opening", ["other", "opening"], "recipient")
        self.assertEqual(path, dict(early="shared", later="distinct", joint="shared"))
        self.assertEqual(progression(groups, ["other"], "opening", [], "recipient")["joint"], "unknown")
        self.assertEqual(progression(groups, ["other"], "opening", ["opening"], "recipient")["joint"], "distinct")
        self.assertEqual(progression(groups, ["other"], "opening", ["recipient"], "recipient")["joint"], "shared")


if __name__ == "__main__":
    unittest.main()
