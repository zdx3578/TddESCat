"""Standalone historical reports require a producer and an externally pinned receipt."""
import inspect
import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from scripts.v21_capture_identity import file_digest
from tests.bench.v22_revision_review import review_revisions, standalone_regions


class OriginTests(TestCase):
    def test_field_erasure_cannot_downgrade_default_or_claim_an_old_build(self):
        self.assertIs(inspect.signature(review_revisions).parameters["strict_regions"].default, True)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("frozen.json", "lineages.json", "review.jsonl.gz"):
                (root/name).write_bytes(b"{}")
            summary = root/"report.json"
            seal = dict(seal=file_digest(root/"frozen.json"), trace=file_digest(root/"review.jsonl.gz"),
                        lineages=file_digest(root/"lineages.json"), method_protocol=7)
            summary.write_text(json.dumps(seal))
            self.assertTrue(standalone_regions(root))
            with self.assertRaisesRegex(ValueError, "ordered reading version"):
                review_revisions(root, {}, root)
            with self.assertRaisesRegex(ValueError, "contract"):
                review_revisions(root, {}, root, strict_regions=None)
            source = "a"*40, file_digest(summary)
            with patch("scripts.v22_phase_contract.contract_at", return_value=False):
                self.assertFalse(standalone_regions(root, source))
                nested = root/"revisions"
                nested.mkdir()
                (root/"manifest.json").write_bytes(b"{}")
                (nested/"report.json").write_bytes(summary.read_bytes())
                with self.assertRaisesRegex(ValueError, "override"):
                    standalone_regions(nested, source)
                summary.write_text(json.dumps(dict(seal, changed=True)))
                with self.assertRaisesRegex(ValueError, "independent"):
                    standalone_regions(root, source)
            old_region = "6adb69a229c530a415ed15ce7da4c92a3c1b112d", file_digest(summary)
            self.assertTrue(standalone_regions(root, old_region))
            old_projection = "dedf85c4ae53b80475d1b4fb1290bbe374d41a76", file_digest(summary)
            self.assertTrue(standalone_regions(root, old_projection))
            with (patch("scripts.v22_phase_contract.contract_at", return_value=True),
                  patch("scripts.v22_phase_contract.availability_at", return_value=True)):
                with self.assertRaisesRegex(ValueError, "legacy"):
                    standalone_regions(root, (source[0], file_digest(summary)))
