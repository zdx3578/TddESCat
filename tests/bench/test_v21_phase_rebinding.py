import json
import os
from pathlib import Path
import tomllib
import unittest

import numpy as np

from tests.bench.v21_phase_rebinding import CONFIG, Phases, match_scores


class PhaseRebinding(unittest.TestCase):
    def test_empty_and_tied(self):
        space = Phases(tomllib.loads(CONFIG.read_text())["symbols"])
        attrs = [("a", "x")]
        self.assertEqual(space.score([], [attrs, attrs])["scores"], [None, None])
        self.assertEqual(space.score(attrs, [attrs, attrs*3])["ties"], [2])
        with self.assertRaisesRegex(ValueError, "score"):
            match_scores([1], [0.5], space.tol)

    @unittest.skipUnless(os.getenv("TDDE_V21_PHASE"), "Requires frozen Julia phase trial")
    def test_independent_phase_encoding_and_conjugate(self):
        f = json.loads(Path(os.environ["TDDE_V21_PHASE"]).read_bytes())
        cfg = tomllib.loads(CONFIG.read_text())["symbols"]
        self.assertEqual(f["config"], cfg)
        space = Phases(cfg)
        original = f["original"]
        target = space.structure(original)
        np.testing.assert_allclose(target, np.array(f["real"]) + 1j*np.array(f["imag"]), atol=1e-13, rtol=0)
        expected = space.score(original, [f["swapped"], original, original*2])
        match_scores(f["choices"]["scores"], expected["scores"], space.tol)
        self.assertEqual(f["choices"]["order"], expected["order"])
        self.assertEqual(f["choices"]["groups"], expected["ties"])
