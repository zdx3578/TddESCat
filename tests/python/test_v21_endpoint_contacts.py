import unittest

from scripts.v14_public_validation import (
    transition_condition_language,
    transition_condition_scene,
    transition_condition_value,
)


def support(x, side, n):
    frame = [[0] * 14 for _ in range(9)]
    for y in range(3, 6):
        frame[y][x:x + 2] = [3, 3]
    for y in range(3, 3 + n):
        frame[y][x + (2 if side == "right" else -1)] = 4
    return frame, transition_condition_scene(frame, dict(id=6, x=x, y=3)), [], []


class Contacts(unittest.TestCase):
    def test_unordered_neighbours_allow_multiple_visible_oriented_counts(self):
        rows = [support(3, "left", 2), support(3, "right", 2), support(3, "right", 1)]

        def cuts(labels):
            return [t["atom"] for t in transition_condition_language(rows, labels)
                    if t["required"] and t["atom"][0] == "contact_count_at_least"
                    and t["atom"][1] == [0, 0] and t["atom"][4:] == [[1, 0], 4, 2]]

        self.assertEqual(cuts(None), [])
        self.assertEqual(cuts([True] * 3), [])
        atom, = cuts([True, False, True])
        self.assertEqual([transition_condition_value(atom, *row) for row in rows], [False, True, False])
        self.assertIs(transition_condition_value(atom, *support(8, "right", 2)), True)
        self.assertIsNone(transition_condition_value(atom, *support(12, "left", 2)))
        for suffix in (([1, 1], 4, 2), ([1, 0], False, 2), ([1, 0], 4, 0)):
            with self.assertRaises(ValueError):
                transition_condition_value([*atom[:4], *suffix], *rows[0])
