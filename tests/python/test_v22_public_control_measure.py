"""A preparation may be diagnostic even when a downstream reader can be executed."""
import unittest

from tests.bench.v22_public_control_measure import use, admission, paired


def original():
    return dict(caller=[2, -1, -1], index=1, step=2,
                history_use=dict(next=dict(status="executed", event="later", step=3, action=[2, -1, -1])))


def sample(status="complete", errors=2):
    return dict(status=status, reproduced=True, result=dict(
        goal=dict(net=1, achieved=2, net_outside=3, compatible=True),
        errors=errors, progress=0, eligible=True))


class Measurement(unittest.TestCase):
    def test_only_original_authorized_caller_can_count_as_historical_use(self):
        h = [{}, {}, dict(step=3, event="later", action=(2, -1, -1), response={"end": 1})]
        case = original()
        self.assertTrue(use(case, h, True, {"end": 1})["used"])
        self.assertFalse(use(case, h, False, {"end": 1})["used"])
        self.assertFalse(use(dict(case, history_use=dict(next=None)), h, True, {"end": 1})["used"])
        self.assertFalse(use(case, h, True, {"end": 2})["reproduced"])
        with self.assertRaises(ValueError):
            use(dict(case, caller=[3, -1, -1]), h, True, {"end": 1})

    def test_qualify_only_the_branch_with_real_inputs_and_no_protection_loss(self):
        opening = dict(throughout=0, endpoint=0, goal=True)
        self.assertTrue(admission(opening, "natural"))
        self.assertFalse(admission(dict(opening, endpoint=2), "natural"))
        self.assertFalse(admission(dict(opening, goal=False), "natural"))
        self.assertFalse(admission(dict(opening, throughout=3), "natural"))
        self.assertFalse(admission(opening, "unavailable"))
        self.assertFalse(admission(opening, "rebound"))

    def test_loss_of_a_branch_or_eligibility_is_not_a_payment(self):
        a, b = sample(), sample(errors=5)
        self.assertIsNone(paired(a, sample("incomplete")))
        self.assertEqual(paired(a, b)["errors"], -3)
        b["result"]["eligible"] = False
        record = paired(a, b)
        self.assertFalse(record["both"])
        self.assertEqual(record["compatible"], 1)
        self.assertIsNone(paired(dict(a, reproduced=False), b))


if __name__ == "__main__":
    unittest.main()
