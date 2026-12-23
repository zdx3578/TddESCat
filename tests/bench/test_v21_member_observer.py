import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_member_observer import average, learn_fields, verify, verify_arms


def row(held, index, group, cost):
    return dict(group=group, direct_ns=50+cost, demand_ns=45, observe_ns=5,
                features=[held, index, True, False, False])


class MemberObserverAudit(unittest.TestCase):
    def test_joint_missing_reads(self):
        rows = [row(a, b, "one", 10 if a != b else -10) for a in (False, True) for b in (True, False)]
        self.assertEqual(learn_fields(rows), ["retained_term", "indexed_input"])
        self.assertEqual(learn_fields([rows[0]]), [])
        self.assertEqual(average([rows[0]] * 400 + [row(True, True, "two", -20)])["ns"], -5)

    @unittest.skipUnless(os.getenv("TDDE_MEMBER_OBSERVER"), "Requires original public membership and price evidence")
    def test_held_groups(self):
        public, source, learned, outcome = map(Path, os.environ["TDDE_MEMBER_OBSERVER"].split(":"))
        data = json.loads(outcome.read_bytes())
        stats = verify(public, source, json.loads(learned.read_bytes()), data)
        self.assertGreater(stats["overall"]["selected"], 0)
        self.assertGreater(stats["overall"]["groups"], 1)
        i, item = next((i, item) for i, item in enumerate(data["calls"], 1) if item["decisions"])
        sample = next(x for x in item["decisions"] if x["arm"] == "combined")
        expected = sample["result"]["verdict"]
        proofs = {sample["result"]["witness"]}
        for name, value in (("approval", "unrelated"), ("estimate_ns", -1), ("route", "revoked")):
            original = sample[name]
            sample[name] = value
            with self.assertRaises(ValueError):
                verify_arms(item, data["approval"], expected, proofs, i)
            sample[name] = original


if __name__ == "__main__":
    unittest.main()
