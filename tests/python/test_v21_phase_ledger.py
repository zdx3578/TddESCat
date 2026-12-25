from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import gzip
import unittest

import numpy as np

from tests.bench.v21_phase_ledger import rows, sealed


class PhaseMetrics(unittest.TestCase):
    def test_reversion_changes_reference(self):
        frame = np.array([[0, 1]])
        changed = np.array([[1, 1]])
        initial, last = list(rows(frame, [changed, frame], [changed, frame]))
        self.assertEqual(initial[:3], (1, 1, 0))
        self.assertEqual(last[:3], (2, 1, 1))
        self.assertEqual(last[3:8], (1, 1, 1, 1, 1))
        self.assertEqual(last[8:], (0, 0, 0, 2, 2))

    def test_wrong_reference_missing_and_extra(self):
        frame = np.array([[0]])
        images = [np.array([[q]]) for q in (1, 2, 3)]
        _, wrong, extra = rows(frame, images[:2], [frame, *images[1:]])
        self.assertEqual(wrong[:6], (2, 1, 1, 1, 1, 0))
        self.assertEqual(wrong[8:11], (1, 1, 1))
        self.assertEqual(extra[:6], (3, 0, 0, 0, 1, 0))
        self.assertEqual(list(rows(frame, images, []))[2][3:8], (1, 0, 0, 0, 0))
        self.assertEqual(list(rows(frame, images, [frame]))[1][6:8], (0, 0))

    def test_compression_does_not_bypass_digest(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "test.gz").write_bytes(gzip.compress(b"issued"))
            stamp = sha256(b"issued").hexdigest()
            self.assertEqual(sealed(d, "test", stamp).read(), "issued")
            (d / "test").write_bytes(b"new")
            with self.assertRaises(ValueError):
                sealed(d, "test", stamp)
