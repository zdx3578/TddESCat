"""Only frozen commands enter the fresh SDK study. Preserve every late discrepancy."""
from collections import Counter
import gzip
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from scripts.v22_generated_reads import Prefix, original
from scripts.v22_operational import digest
from scripts.v22_phase_trials import Log, challenge, commands, event_key


class PhaseTrials(unittest.TestCase):
    def test_schedule_ignores_every_old_receipt_and_model(self):
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder)/"old.gz"
            with gzip.open(src, "wb") as trace:
                for x in (2, 3):
                    trace.write(b'{"kind":"dispatch","number":'+str(x-1).encode()+
                                b',"value":{"action":[6,'+str(x).encode()+b',4],"prohibited":"old"}}\n')
                    trace.write(b'{"kind":"receipt","answer":not-an-answer}\n')
            self.assertEqual(commands(src, 2), [[6, 2, 4], [6, 3, 4]])
            self.assertRaises(ValueError, commands, src, 3)
            self.assertRaises(ValueError, commands, src, 0)

    def test_removed_event_breaks_its_successor_and_does_not_grant_a_claim(self):
        image = np.array([[0, 0]], dtype=np.uint8)
        samples = [original(dict(before_ref=f"e{i-1}", event_id=f"e{i}"), [6, i, i], image.ravel(),
                            [image.ravel()]) for i in (1, 2)]
        prefix = Prefix(samples, image, [6, 1, 0])
        claim = dict(id="frozen", options=[dict(proof=["e1", "e2"])])
        plan = dict(version=1, image="image", extent=[1, 2], before="e2", command=prefix.command)
        restored = dict(plan, reads=["e2"], anchor="e2", rows=[], repairs=[], untouched=2, phases=[],
                        order=dict(ports=[], edges=[]))
        restored["seal"] = digest(restored)
        plan["region"] = claim
        paid = dict(status="settled", region=dict(id="frozen", status="supported"))
        proof = dict(id="frozen", qualified=True,
                     changes=[dict(ref="e1", retired="frozen", restored=restored),
                              dict(ref="e2", retired="frozen", restored=None)])
        totals = Counter()
        challenge(prefix, plan, paid, proof, totals)
        self.assertEqual(totals, Counter(withdrawals=2, closed=2))
        restored["reads"].insert(0, "e1")
        del restored["seal"]
        restored["seal"] = digest(restored)
        self.assertRaises(ValueError, challenge, prefix, plan, paid, proof, Counter())
        proof["changes"].pop()
        self.assertRaises(ValueError, challenge, prefix, plan, paid, proof, Counter())

    def test_timing_and_physical_chain_are_checked(self):
        trace = io.BytesIO()
        with patch("scripts.v22_phase_trials.time_ns", side_effect=[2, 4, 8]), patch(
                "scripts.v22_phase_trials.os.fsync") as barrier, patch.object(trace, "fileno", return_value=5):
            output = Log(trace, "origin", True)
            output.issue(1, [6, 2, 3], {"frozen": "yes"})
            first = output.link
            barrier.assert_called_once_with(5)
            output.record(1, "reply", [1, 2])
            output.record(1, "settled", {"earned": False})
        original = trace.getvalue()

        def review(raw, origin="origin"):
            audit = Log(io.BytesIO(raw), origin, False)
            self.assertEqual(audit.issue(1, [6, 2, 3]), {"frozen": "yes"})
            self.assertEqual(first, audit.link)
            self.assertEqual(audit.record(1, "reply"), [1, 2])
            self.assertEqual(audit.record(1, "settled"), {"earned": False})
            return audit.finish()

        self.assertEqual(review(original), output.link)
        for old, new in [(b"yes", b"no"), (b'"ns":4', b'"ns":1'), (b"false", b"true"), (b"2,3", b"3,3")]:
            self.assertNotEqual(old, new)
            self.assertRaises(ValueError, review, original.replace(old, new))
        self.assertRaises(ValueError, review, original, "another")
        self.assertRaises(ValueError, review, original+original)
        self.assertNotEqual(event_key(first, 1, {"receipt": 1}), event_key(first, 2, {"receipt": 1}))


if __name__ == "__main__":
    unittest.main()
