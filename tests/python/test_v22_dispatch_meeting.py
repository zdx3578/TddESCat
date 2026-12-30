import unittest

from tests.bench.v22_dispatch_meeting import agreement, cohort


def view(before, final, output, without):
    report = dict(input="pixels", actual="received", output=output, single=dict(output=without))
    return dict(trace=[dict(certificate=dict(receipt=before)), dict(certificate=dict(receipt=final))],
                proof=dict(receipt="first"), result=dict(final=dict(reading=report)))


class Meeting(unittest.TestCase):
    def test_same_visible_colours_need_not_have_the_same_command_result(self):
        a = view("A", "f", "new", "old")
        b = view("B", "f", "old", "old")
        self.assertFalse(agreement(a, b)["same_context"])
        c = view("A", "g", "old", "old")
        self.assertFalse(agreement(a, c)["same_context"])
        d = view("A", "f", "old", "old")
        same = agreement(a, d)
        self.assertTrue(same["same_context"])
        self.assertFalse(same["same_output"])
        self.assertTrue(same["same_censored"])

    def test_different_member_feedback_must_not_become_a_zero_error(self):
        case = dict(status="complete", first=dict(total=2, hits=1, initial=0, outside=1, drift=0),
                    result=dict(progress=0, whole=dict(hits=0, net=0, outside=2, visits=4, drift=1, complete=False),
                                final=dict(same_role=False, same_members=False, member_errors=None, errors=2)))
        counts = cohort([case, dict(status="no_opportunity")])
        self.assertEqual(counts["complete"], 1)
        self.assertEqual(counts["unavailable"], 1)
        self.assertEqual(counts["same_members"], 0)
        self.assertNotIn("member_errors", counts)
        self.assertEqual(counts["errors"], 2)


if __name__ == "__main__":
    unittest.main()
