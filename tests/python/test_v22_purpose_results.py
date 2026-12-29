"""Do not credit a retained command or count the same physical comparison twice."""
import unittest

from tests.bench.v22_purpose_results import contrast, occurrences, windows


class ScopeTests(unittest.TestCase):
    def test_no_inference_from_unchanged_unknown_or_different_prefix(self):
        case = dict(labels=dict(original=0, same=0, drop=1, unobserved=None))
        row = dict(arms=[dict(recovered=True, progress=0, follow=[], immediate={}),
                         dict(recovered=None, progress=0, follow=[], immediate={})])
        self.assertIsNone(contrast(case, row, "original", "same"))
        self.assertIsNone(contrast(case, row, "unobserved", "same"))
        row["arms"][0]["recovered"] = False
        self.assertIsNone(contrast(case, row, "original", "drop"))

    def test_one_arm_is_counted_once_per_distinct_prefix_command_pair(self):
        p = dict(game="anonymous", prefix="p", labels=dict(original=0, candidate=1,
                 proposed=1, removed=2, **{"denied-0": 2, "denied-1": 2}))
        self.assertEqual(list(windows(p)), [("candidate", "denied-0")])
        p["labels"]["candidate"] = 2
        self.assertEqual(list(windows(p)), [])

    def test_qualification_switch_is_not_an_additional_observation(self):
        baseline = dict(alternate=dict(purpose=dict(replacement="p")), vote=dict(choice=[2, -1, -1]))
        changed = dict(alternate=dict(purpose=dict(replacement=None)), vote=dict(choice=[3, -1, -1]))
        row = dict(baseline, changes=[dict(changed, exclude=["p"], targets=[["single", "i"], ["group", "i"]]),
                                      dict(baseline, exclude=[], targets=[["restore", None]])])
        impact = occurrences([row])
        self.assertEqual(impact["single"]["changed"], 1)
        self.assertEqual(impact["group"]["changed"], 1)
        self.assertEqual(impact["distinct"]["withdrawn"], 1)
        self.assertEqual(impact["distinct"]["total"], 1)
        self.assertEqual(impact["restore"]["total"], 1)


if __name__ == "__main__":
    unittest.main()
