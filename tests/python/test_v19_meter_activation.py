import unittest
from collections import Counter

from tests.bench.v19_meter_activation import check_partition, retained_reasons


class MeterReductionAudit(unittest.TestCase):
    def test_retained_rows_need_a_live_replacement_in_the_same_bucket(self):
        old, other = "definition-role/old", "definition-role/current"
        examples = {"primary": ([], 1, True), "historical": ([old], 2, True),
                    "coincident": ([old, ""], 1, True), "unknown": ([old], 1, False),
                    "current": ([old, other], 1, True), "slot": ([old, "x"], 1, True)}
        now = {old: 0, other: 1, "x": 0}
        self.assertEqual(retained_reasons(examples, now, examples, {old}), dict(
            no_same_value_in_partition=1, same_value_requires_eligibility_review=1,
            unproven_value=1, other_named_operand=1))
        self.assertEqual(retained_reasons(examples, now, ["coincident"], {old}),
                         {"no_same_value_in_partition": 1})
        for slots in ({}, {old: False}, {old: 1}):
            self.assertEqual(retained_reasons(examples, slots, ["historical"], {old}),
                             {"unread_or_nonzero_slot": 1})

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
