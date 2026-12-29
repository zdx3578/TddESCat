"""An altered pre-trigger step or a repeated query must not pass as a comparison."""
from copy import deepcopy
import unittest

from tests.bench.v22_phase_recovery import aligned, describe


class PhaseRecovery(unittest.TestCase):
    def setUp(self):
        self.a = [dict(step=i, command=[6, i, i], observation=str(i), result="refuted" if i == 2 else "supported",
                       planned=5, actual=3 if i == 2 else 5, reason=[] if i != 2 else [1, 3],
                       added=10, question=False) for i in range(1, 4)]
        self.b = deepcopy(self.a)
        self.b[2].update(command=[6, 1, 2], observation="other", question=True)

    def test_matching_old_trigger_and_first_different_action(self):
        self.assertEqual(aligned(self.a, self.b, 2)["first_changed"], 3)
        for key in ("observation", "reason", "command"):
            changed = deepcopy(self.b)
            changed[1][key] = None
            self.assertRaises(ValueError, aligned, self.a, changed, 2)
        self.assertRaises(ValueError, aligned, self.a, self.b, 1)

    def test_unduplicated_questions_and_loss(self):
        out = describe(self.b)
        self.assertEqual(out["verified_additions"], 20)
        self.assertEqual(out["questions"], 1)
        self.assertEqual(out["refuted"], 1)
        self.b[2]["command"] = self.b[0]["command"]
        self.assertRaises(ValueError, describe, self.b)


if __name__ == "__main__":
    unittest.main()
