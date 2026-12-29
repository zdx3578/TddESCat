import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.bench.v22_dispatch_continuations import sealed, validate_original


class Commitments(unittest.TestCase):
    def test_precommitment_cannot_be_changed_after_measurement(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"q.json"
            value = dict(command=[6, 0, 1], expected="claim")
            stamp = sealed(path, value, True)
            self.assertEqual(stamp, sealed(path, value, False))
            with self.assertRaises(ValueError):
                sealed(path, dict(value, command=[6, 1, 0]), False)
            with self.assertRaises(ValueError):
                sealed(path, value, True)

    def test_reject_rebinding_the_original_prefix(self):
        row = dict(action=[1, -1, -1], event="e", step=3)
        actual = dict(response=dict(state="READY"), action=(1, -1, -1), event="e", step=3)
        self.assertTrue(validate_original(True, row, actual, actual["response"]))
        self.assertFalse(validate_original(True, row, actual, dict(state="OTHER")))
        self.assertIsNone(validate_original(False, row, actual, dict(state="OTHER")))
        with self.assertRaises(ValueError):
            validate_original(True, dict(row, action=[2, -1, -1]), actual, actual["response"])


if __name__ == "__main__":
    unittest.main()
