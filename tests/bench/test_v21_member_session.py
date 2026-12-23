import unittest

from tests.bench.v21_join_replay import digest
from tests.bench.v21_member_session import inspect_use, stamped


class MembershipTransaction(unittest.TestCase):
    def test_seal(self):
        record = dict(before="e2", sequence=3, trials=[], counters=dict(eligible=1))
        record["seal"] = digest(record)
        self.assertEqual(stamped(record, "seal"), record["seal"])
        record["counters"]["eligible"] += 1
        with self.assertRaises(ValueError):
            stamped(record, "seal")

    def test_approval_requires_later_group_and_cell(self):
        program = dict(source=[dict(group="discovery")])
        auth = dict(approved=[dict(key=[False])], source=[dict(group="validation")],
                    roots=[dict(group="handler")], through=8)
        inspect_use("demand", "demand", [False], auth, program, "fresh", 9)
        for origin, step, cell in (("handler", 9, False), ("validation", 9, False),
                                   ("discovery", 9, False), ("fresh", 8, False), ("fresh", 9, True),
                                   (None, 9, False)):
            with self.subTest(origin=origin, step=step, cell=cell), self.assertRaises(ValueError):
                inspect_use("demand", "demand", [cell], auth, program, origin, step)
        with self.assertRaises(ValueError):
            inspect_use("demand", "demand", [False], None, None, "fresh", 9)
        with self.assertRaises(ValueError):
            inspect_use("demand", "direct", [False], auth, program, "fresh", 9)


if __name__ == "__main__":
    unittest.main()
