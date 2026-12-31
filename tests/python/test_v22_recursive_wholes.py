import unittest

import numpy as np

from scripts.v22_generated_reads import original
from scripts.v22_recursive_wholes import interface


def signal(masks, width):
    prior = np.zeros(len(masks), dtype=np.uint8)
    windows = []
    current = prior.copy()
    for i in range(width):
        for j, mask in enumerate(masks):
            if mask & (1 << i):
                current[j] = i+1
        windows.append(current.copy())
    return original(dict(event_id="paid", before_ref="prefix"), [1, -1, -1], prior, windows)


class RecursiveWholeTests(unittest.TestCase):
    def test_refine_twice_and_reject_open_domain(self):
        sample = signal([0, 3, 5, 6, 6], 3)
        for column in (1, 3):
            machine = interface(sample, column)
            self.assertEqual(machine.trace, [2, 5, 8])
            self.assertEqual([machine.decompose(i) for i in machine.strict], [[2, 3], [2, 4], [3, 4]])
            self.assertIsNone(interface(sample, column, budget=machine.work-1))
            self.assertEqual(interface(sample, column, budget=machine.work), machine)
        with self.assertRaises(ValueError):
            interface(sample, 4)

    def test_cover_and_reopen(self):
        sample = signal([0, 1, 3, 6, 12], 4)
        for use in ("exists", "count", "identity"):
            instance = interface(sample, 1, use)
            i, j = [instance.states.index(s) for s in ({3}, {3, 4})]
            self.assertEqual(instance.partition[i] == instance.partition[j], use == "exists")
        for column in (1, 2, 3):
            self.assertFalse(interface(signal([0, 0], 4), column).strict)
