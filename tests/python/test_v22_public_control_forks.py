import copy
import unittest

from scripts.v22_operational import digest
from tests.bench.v22_public_control_forks import actions, sequence, resolve, compatible, first_usable


class Wires(unittest.TestCase):
    def test_actions_require_one_probe_per_identical_physical_opening(self):
        point = "p0"
        base = dict(game="test-1", plan=dict(prefix=point, selected=[6, 1, 0], alternative=[6, 0, 1]))
        candidate = actions(base)
        self.assertNotEqual(candidate["selected"]["key"], candidate["alternative"]["key"])
        self.assertEqual(candidate, actions(copy.deepcopy(base)))
        with self.assertRaises(ValueError):
            actions(dict(base, plan=dict(base["plan"], selected=base["plan"]["alternative"])))

    def test_full_normalized_receipt_and_previous_time_identify_a_wire(self):
        prefix = digest(["test"])
        one = dict(action=(0, -1, -1), response=dict(view=1), prefix=prefix)
        two = dict(action=(1, -1, -1), response=dict(view=2))
        suffix = sequence("test", [one, two])
        self.assertNotEqual(suffix, sequence("test", [one, dict(two, response=dict(view=3))]))
        self.assertEqual(suffix, sequence("test", [one, dict(two, prefix=sequence("test", [one]))]))
        self.assertEqual(prefix, sequence("test", []))

    def test_previous_shipment_is_tied_to_a_single_producer_stage(self):
        record = dict(build="a", stage="public50", budget=50, manifest="m", games=["x"], formal=False)
        sealed = dict(record, formal=True, games=["x", "y"])
        self.assertTrue(compatible(record, sealed))
        for key in ("build", "stage", "budget", "manifest"):
            self.assertFalse(compatible(record, dict(sealed, **{key: None})))

    def test_missing_wire_is_not_a_second_opportunity_or_zero_score(self):
        self.assertEqual(resolve(True, False, False), "shared")
        self.assertEqual(resolve(False, True, True), "reused")
        self.assertEqual(resolve(False, False, False), "new")
        with self.assertRaises(ValueError):
            resolve(False, False, True)

    def test_first_receipt_keeps_its_own_deadline(self):
        same = dict(frame=[[[1]]], levels_completed=0, state="NOT_FINISHED", full_reset=False)
        end = dict(same, levels_completed=1)
        self.assertTrue(first_usable(same, same, same, "aligned"))
        self.assertTrue(first_usable(same, same, None, "aligned"))
        self.assertFalse(first_usable(same, same, end, "aligned"))
        self.assertFalse(first_usable(same, end, end, "aligned"))
        self.assertFalse(first_usable(same, None, None, "divergent"))
        self.assertFalse(first_usable(same, same, None, "boundary"))


if __name__ == "__main__":
    unittest.main()
