"""The reset screen and its menu are the only inputs to the initial sample."""
import unittest
from unittest.mock import patch

from scripts.v22_phase_trials import opening, collect


class PhaseOpening(unittest.TestCase):
    def test_anchors_use_distinct_paid_ports_within_budget(self):
        frame = [[4, 4, 4, 4], [4, 5, 5, 4], [4, 4, 4, 4]]
        schedule = opening(frame, [6], 3)
        self.assertEqual(schedule["commands"][:2], [[6, 0, 0], [6, 3, 2]])
        self.assertEqual(len(set(map(tuple, schedule["commands"]))), 3)
        self.assertEqual(schedule["components"], 2)
        self.assertEqual(opening([[1]], [6], 8)["commands"], [[6, 0, 0]])
        self.assertRaises(ValueError, opening, frame, [1, 2], 3)
        self.assertRaises(ValueError, opening, frame, [6], 0)
        self.assertRaises(ValueError, opening, frame, [6], True)

    def test_no_archive_during_reset_replay(self):
        with patch("scripts.v22_phase_trials.stimulus", side_effect=AssertionError):
            self.assertRaises(ValueError, collect, "anonymous", 2, None, questions=1, from_reset=True,
                              prefix_ticket="archive")
            self.assertRaises(ValueError, collect, "anonymous", 2, None, questions=0, from_reset=True)


if __name__ == "__main__":
    unittest.main()
