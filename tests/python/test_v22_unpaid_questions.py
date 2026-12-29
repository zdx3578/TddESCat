import unittest

from tests.bench.v22_unpaid_questions import dispatch, matches, ranked


class UnpaidQuestionTests(unittest.TestCase):
    def test_coordinate_and_command_binding_never_admit_lookalikes(self):
        reader = dict(ports=[2, 1], reference={(4, 0, (6*65+2)*65+3): 8})
        self.assertTrue(matches([6, 1, 2], reader))
        self.assertFalse(matches([6, 2, 1], reader))
        self.assertFalse(matches([1, -1, -1], reader))
        self.assertTrue(matches([1, -1, -1], dict(reader, ports=[2])))

    def test_partition_does_not_drop_unqueried_legal_commands(self):
        reader = dict(ports=[1], reference={(0, 4225): 0})
        choices, removed = dispatch([1, 2, 6, 7], [[0]*64]*64, [reader])
        self.assertEqual(choices, [(1, -1, -1)])
        self.assertEqual(removed, dict(menu=4099, isolated=1, incompatible=4097))
        with self.assertRaises(ValueError):
            dispatch([1, 1], [[1]], [reader])

    def test_ranking_does_not_promote_ineligible_or_later_alternatives(self):
        def group(seq, cmd, fresh, expected, direct, accepted=True):
            row = dict(status="issued" if accepted else "different-key", expected=expected, direct=direct,
                       neutral=direct, new_row=fresh)
            return dict(sequence=seq, command=[cmd, -1, -1], new_context=fresh, offers=[row])
        cases = [group(0, 1, True, 0, 9, False), group(3, 1, True, 0, 1), group(2, 1, True, 3, 3),
                 group(2, 3, False, 5, 3), group(2, 2, False, 5, 3)]
        self.assertEqual(ranked(cases), cases[4])
        self.assertIsNone(ranked(cases[:1]))
