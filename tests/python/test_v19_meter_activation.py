import unittest
from collections import Counter

from tests.bench.v19_meter_activation import check_partition


class MeterReductionAudit(unittest.TestCase):
    def test_primary_and_absent_operand_require_a_matching_independent_value(self):
        name = "definition-role/old"
        images = {"primary": ([], 1, True), "old": (["", name], 1, True), "other": ([], 0, True)}
        usage = Counter()
        kept = {"primary": 1, "other": 0}
        self.assertEqual(check_partition(images, {name: 0}, kept, usage), 1)
        self.assertEqual(usage, {(name,): 1})
        for changed in ((["", name], 2, True), (["", name], 1, False),
                        ([name], None, True), ([name, "current"], 1, True), ([""], 1, True)):
            with self.assertRaises(ValueError):
                check_partition(dict(images, old=changed), {name: 0}, kept, Counter())
        for slots in ({name: 1}, {}):
            with self.assertRaises(ValueError):
                check_partition(images, slots, kept, Counter())
        with self.assertRaises(ValueError):
            check_partition(dict(images, primary=([name], 1, True)), {name: 0}, kept, Counter())
