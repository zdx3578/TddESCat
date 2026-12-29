"""The last observation changes which terminal use can be prepared."""
from unittest import TestCase

from tests.bench.v22_handoff_refinement import contrast


class RefinedBinding(TestCase):
    def test_current_screen_does_not_count_as_a_new_sample(self):
        before = [dict(program="p", command=[4, -1, -1], holds=[[1, 0, 1]], sources=["seed"], scope="old")]
        after = [dict(program="q", command=[4, -1, -1], holds=[[2, 0, 3]], sources=["other", "probe"], scope="new")]
        raw = contrast(before, after, "probe")
        self.assertEqual(raw["removed"], ["old"])
        self.assertEqual(raw["added"], ["new"])
        self.assertEqual(raw["confirmed"], ["new"])
        self.assertEqual(contrast(before, before, "probe")["confirmed"], [])
        with self.assertRaises(ValueError):
            contrast(after, before, "probe")
        with self.assertRaises(ValueError):
            contrast(before, [*after, *after], "probe")
        with self.assertRaises(ValueError):
            contrast(before, [dict(after[0], scope="old")], "probe")
