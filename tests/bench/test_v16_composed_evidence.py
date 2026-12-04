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


class VisualJointEvidenceTest(unittest.TestCase):
    def test_displacement_reads_both_coordinates_and_abstains_on_two_endpoints(self):
        from scripts.v14_public_validation import check_scoped_joint_visual
        from tests.bench.v14_numeric_process import components as visual_components

        before, after = ([[0] * 8 for _ in range(6)] for _ in range(2))
        before[1][1:3] = [4, 4]
        after[3][4:6] = [4, 4]
        prior = dict(game_id="mixed", guid="test", levels_completed=0, state="NOT_FINISHED", frame=[before])
        response = dict(prior, frame=[after])
        event = dict(action=dict(id=1))
        query = dict(expression=dict(family="translation"), operand=[[1, 1, 4], [2, 1, 4]], window="final", phase=-1)

        def groups(index):
            return visual_components(before if index == -1 else after)

        measured = dict(observable=True, raw_value=[3, 2])
        check_scoped_joint_visual(query, measured, event, prior, response, groups)
        with self.assertRaisesRegex(ValueError, "original component"):
            check_scoped_joint_visual(query, dict(measured, raw_value=[3, 3]), event, prior, response, groups)
        after[5][1:3] = [4, 4]
        check_scoped_joint_visual(query, dict(observable=False, raw_value=None), event, prior, response, groups)
        with self.assertRaisesRegex(ValueError, "original component"):
            check_scoped_joint_visual(query, measured, event, prior, response, groups)
