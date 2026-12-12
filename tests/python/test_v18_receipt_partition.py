"""Finite output classes and frozen comparison cutoffs."""

from itertools import permutations
import unittest

from scripts.v14_public_validation import receipt_partition, receipt_partition_key


class ReceiptPartitionTest(unittest.TestCase):
    def test_observable_classes(self):
        outputs = [dict(frame=f, shape=[1], actions=[a]) for f, a in ((4, 1), (4, 2), (4, 1), (5, 1))]
        for order in permutations(range(4)):
            rows = [(k, i, outputs[i]) for k, i in enumerate(order)]
            classes = receipt_partition(rows, 4)
            self.assertEqual(len(classes), 3)
            self.assertEqual([receipt_partition_key(g) for g in classes],
                             list(dict.fromkeys(receipt_partition_key(q) for _, _, q in rows)))
            self.assertEqual(next(g["sources"] for g in classes if len(g["sources"]) == 2),
                             [i for i in order if i in (0, 2)])
            self.assertEqual(receipt_partition([*rows, (4, 4, outputs[0])], 4), classes)
            for change in (dict(frame=6), dict(actions=[3]), dict(shape=[2])):
                with self.assertRaises(ValueError):
                    receipt_partition([*rows, (4, 4, dict(outputs[0], **change))], 4)
