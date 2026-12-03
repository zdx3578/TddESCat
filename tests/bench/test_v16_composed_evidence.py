import unittest

from tests.bench.v14_construction_process import bound_incidence, components


class CountIncidenceTest(unittest.TestCase):
    def test_empty_membership_and_malformed_binding_are_distinct(self):
        frame = [[1, 0], [0, 1]]
        grouping = components(frame, False)
        empty = dict(count_domain="set", members=[], support=[])
        self.assertEqual(bound_incidence(frame, grouping, 8, empty), "0" * 16)
        members = [[[0, 0, 1]], [[1, 1, 1]]]
        bound = dict(empty, members=members, support=members[0] + members[1])
        self.assertEqual(bound_incidence(frame, grouping, 8, bound), "1" + "0" * 15)
        self.assertEqual(bound_incidence(frame, grouping, 8, dict(bound, members=[members[0]] * 2)), "?" * 16)
        with self.assertRaisesRegex(ValueError, "support differs"):
            bound_incidence(frame, grouping, 8, dict(bound, support=[]))
