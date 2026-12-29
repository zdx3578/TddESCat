import unittest

from scripts.v22_fresh_regions import select, seed


class FirstFrameTests(unittest.TestCase):
    def test_seed_has_replayable_provenance_and_one_legal_origin_per_component(self):
        frame = [[5, 5, 5], [5, 3, 5], [5, 5, 5]]
        setup = seed(frame, [6])
        self.assertEqual(set(map(tuple, setup["commands"])), {(6, 0, 0), (6, 0, 1), (6, 1, 1), (6, 2, 2)})
        self.assertEqual(setup["components"], 2)
        self.assertEqual(setup["positions"], 9)
        self.assertEqual(seed(frame, [6]), setup)
        self.assertRaises(ValueError, seed, frame, [1, 3])
        self.assertRaises(ValueError, seed, [[1], [2, 2]], [6])

    def test_no_duplicate_charge_for_the_same_certificate(self):
        choices = [dict(command=[6, x, 1], program="p", kind="interval", witness=[1, 4]) for x in range(3)]
        choices.append(dict(command=[6, 3, 2], program="p", kind="product", witness=[1, 4]))
        support = select(dict(proposals=choices))
        self.assertEqual(len(support), 2)
        self.assertIn([6, 3, 2], support)
        self.assertEqual(support, select(dict(proposals=choices[::-1])))
        self.assertEqual([], select(dict(proposals=[])))
