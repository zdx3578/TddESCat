"""The final checkpoint and sampler costs use distinct clocks."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v19_reflection_audit import checkpoint_coverage
from tddesc_tools.resource_watch import terminal_timing


class TerminalTimingTests(unittest.TestCase):
    def test_head_journal_and_times_are_bound(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            learning = root/"learning"
            journal = learning/"cognitive-journal"
            journal.mkdir(parents=True)
            (root/"blobs").mkdir()
            self.assertIsNone(terminal_timing(root, None))
            (learning/"session.json").write_text('{"terminal_timing_version":1}')
            blob = b'{"event":"e","changes":{"phase":"settled"}}'
            head = sha256(blob).hexdigest()
            (root/"blobs"/head).write_bytes(blob)
            timing = dict(total_before_publication_ns=24, stages_ns=dict(walk_and_evidence_refs_ns=13))
            (journal/"e-settled.json").write_text(json.dumps(dict(manifest=head, timing=timing)))
            cost = dict(timing, manifest=head, publish_and_sync_ns=4)
            target = learning/"terminal-timing.json"
            with self.assertRaises(FileNotFoundError):
                terminal_timing(root, head)
            target.write_text(json.dumps(cost))
            sealed = terminal_timing(root, head)
            self.assertEqual(sealed["sha256"], sha256(target.read_bytes()).hexdigest())
            rows = [dict(kind="checkpoint", manifest=head), dict(kind="end", terminal_timing=sealed)]
            self.assertTrue(checkpoint_coverage(rows, {head: 0})["complete"])
            self.assertFalse(checkpoint_coverage(rows, {"other": 0})["complete"])
            rows[-1]["unsealed_timing"] = head
            with self.assertRaises(ValueError):
                checkpoint_coverage(rows, {head: 0})
            for change in (dict(manifest="wrong"), dict(total_before_publication_ns=25),
                           dict(publish_and_sync_ns=True), dict(stages_ns={}), dict(publish_and_sync_ns=-1)):
                target.write_text(json.dumps(dict(cost, **change)))
                with self.assertRaises(ValueError):
                    terminal_timing(root, head)
