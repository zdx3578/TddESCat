"""Adversarial replay of gap-triggered proposals and support withdrawal."""
from collections import Counter
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from scripts.v22_generated_reads import Prefix, original
from scripts.v22_phase_questions import challenge_group, discover
from scripts.v22_phase_regions import projection
from scripts.v22_phase_trials import stimulus


class PhaseQuestions(unittest.TestCase):
    def setUp(self):
        self.image = np.zeros((4, 4), dtype=np.uint8)
        self.a = self.image.ravel()
        self.b = self.a.copy()
        self.b[2] = 4
        self.samples = [original(dict(before_ref=f"e{i-1}", event_id=f"e{i}"), [6, *xy], self.a,
                                 [self.a, self.b, self.a]) for i, xy in enumerate([(0, 0), (3, 3)], 1)]
        self.seeds = {"e1", "e2"}
        self.paid = {tuple(s.command) for s in self.samples}

    def test_unsupported_opportunity_and_never_paid_command(self):
        choice = discover(self.samples, self.image, self.paid, self.seeds)
        self.assertEqual(choice["command"], [6, 0, 3])
        self.assertEqual(choice["parents"], ["e1", "e2"])
        self.assertEqual(choice["loss"]["site"], 3)
        self.assertEqual(choice["loss"]["observed"], 4)
        self.assertIsNone(discover(self.samples[:1], self.image, self.paid, self.seeds))
        self.assertIsNone(discover(self.samples, 1+self.image, self.paid, self.seeds))
        self.assertIsNone(discover([replace(s, windows=[self.a], words={}) for s in self.samples],
                                   self.image, self.paid, self.seeds))
        self.assertIsNone(discover(self.samples, self.image, {(6, x, y) for x in range(4) for y in range(4)},
                                   self.seeds))
        self.assertNotEqual(choice["command"], discover(self.samples, self.image, self.paid | {(6, 0, 3)},
                                                       self.seeds)["command"])
        other = original(dict(before_ref="e2", event_id="e3"), [6, 1, 1], self.a, [self.a])
        self.assertIsNone(discover(self.samples+[other], self.image, self.paid | {(6, 1, 1)}, self.seeds))

    def test_no_future_packets_or_answers_on_extension(self):
        seed = dict(game="one", source="origin", producer="source", native={}, phase_region_version=1, sdk={},
                    commands=[[6, 0, 0]], ordinary_credit=False, authority=False)
        with tempfile.TemporaryDirectory() as folder, patch("scripts.v22_phase_trials.versions", return_value={}), \
                patch("scripts.v22_phase_trials.action_category_identity", return_value={}), \
                patch("scripts.v22_phase_trials.contract_at", return_value=True):
            path = Path(folder)/"intent.json"
            path.write_text(json.dumps(seed))
            self.assertEqual(stimulus("one", 1, 1, path)[1], seed["commands"])
            self.assertRaises(ValueError, stimulus, "one", 2, 1, path)
            self.assertRaises(ValueError, stimulus, "one", 1, 1, None)
            self.assertRaises(ValueError, stimulus, "one", 1, 0, path)
            self.assertRaises(ValueError, stimulus, "other", 1, 1, path)
            path.write_text(json.dumps(dict(seed, answers=[[0, 1]])))
            self.assertRaises(ValueError, stimulus, "one", 1, 1, path)

    def test_partial_deletion_or_hidden_reissue_must_fail(self):
        prefix = Prefix(self.samples, self.image, [6, 0, 3])
        plan = dict(before="e2", extent=[4, 4], command=prefix.command, image="image", rows=[], phases=[])
        claim = plan["region"] = projection(prefix, plan)
        cut = dict(refs=["e1", "e2"], retired=claim["id"], restored=None)
        proof = dict(all=cut, initial=deepcopy(cut), masked=None)
        totals = Counter()
        challenge_group(prefix, plan, self.seeds, proof, totals)
        self.assertEqual(totals["all_closed"], 1)
        self.assertEqual(totals["initial_closed"], 1)
        self.assertRaises(ValueError, challenge_group, prefix, plan, self.seeds, dict(proof, masked=claim), Counter())
        cut["refs"].pop()
        self.assertRaises(ValueError, challenge_group, prefix, plan, self.seeds, proof, Counter())


if __name__ == "__main__":
    unittest.main()
