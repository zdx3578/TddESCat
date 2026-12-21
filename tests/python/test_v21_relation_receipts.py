"""Every read is still accountable if the guard is retired after one step."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tests.bench import v14_program_process as process


class RelationReceipts(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.public = Path(root.name)
        cert = {"candidates": [{"entry": {"stable_id": ref}} for ref in ("one", "two")]}
        self.ref = process.semantic_digest(cert)
        self.file = self.public / "publication" / "constructed" / (self.ref+".json")
        self.file.parent.mkdir(parents=True)
        self.file.write_text(json.dumps(dict(certificate=cert, certificate_sha256=self.ref)))
        self.atom = dict(kind="relation_predicate", certificate_sha256=self.ref, definition_ids=["one", "two"])
        self.row = dict(definition="two", certificate=self.ref)
        self.offer = dict(action={"id": 4}, relation_reads=[dict(kind="effect_port", port=1, predicate=self.atom)])
        self.decision = dict(candidates=[self.offer, dict(relation_reads=[self.atom])],
                             effect_declarations=[dict(relation_reads=[self.row])])

    def test_distinct_receipts_read_once(self):
        with patch.object(process, "read_public_file", wraps=process.read_public_file) as reader:
            result = process.checked_relation_receipts(self.public, self.decision)
            self.assertEqual(list(result), [self.ref])
            self.assertEqual(reader.call_count, 1)
        self.decision["effect_declarations"].clear()
        self.file.unlink()
        with self.assertRaises(FileNotFoundError):
            process.checked_relation_receipts(self.public, self.decision)

    def test_mismatched_definition_and_corrupted_packet(self):
        self.row["definition"] = "unpaid"
        with self.assertRaisesRegex(ValueError, "unrelated"):
            process.checked_relation_receipts(self.public, self.decision)
        self.atom["definition_ids"].reverse()
        with self.assertRaisesRegex(ValueError, "Candidate"):
            process.checked_relation_receipts(self.public, self.decision)
        self.file.write_text(json.dumps(dict(certificate={}, certificate_sha256=self.ref)))
        with self.assertRaisesRegex(ValueError, "certificate changed"):
            process.checked_relation_receipts(self.public, self.decision)
        self.atom["certificate_sha256"] = "../other"
        with self.assertRaisesRegex(ValueError, "Invalid relation"):
            process.checked_relation_receipts(self.public, self.decision)
