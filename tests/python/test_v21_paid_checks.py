import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v14_public_prefix import checked_payment_seal, checked_payment_index


class PaidCheckTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.public = Path(directory.name)
        self.root = self.public / "learning/paid-checks"
        self.root.mkdir(parents=True)
        self.session = dict(paid_check_version=1, source_capability_version=1)
        self.cmd = "c000000003"
        self.evidence = self.root / (self.cmd + ".json")
        self.decision = dict(paid_check_version=1, command_id=self.cmd)
        self.sha = "c" * 64
        self.event = dict(command_ref=self.cmd, event_id="e3", before_ref="e2", response_blob="b"*64,
                          dispatch=dict(decision_sha256=self.sha), action=dict(id=2))
        self.digest = "f"*64
        self.seal = dict(version=1, command=self.cmd, event="e3", before="e2", response="b"*64,
                         decision=self.sha, check=self.digest)
        self.evidence.write_text(json.dumps(self.seal))

    def check(self):
        checked_payment_seal(self.public, self.session, self.decision, self.event, self.sha, self.digest)
        checked_payment_index(self.public, self.session, {self.cmd})

    def test_seal(self):
        self.check()
        for field in self.seal:
            for value in (None, True, 0, "wrong", "e1"):
                self.evidence.write_text(json.dumps(dict(self.seal, **{field: value})))
                with self.assertRaises(ValueError):
                    self.check()
        self.evidence.write_text(json.dumps(dict(self.seal, fallback=True)))
        with self.assertRaises(ValueError):
            self.check()

    def test_extra_reset_or_unfinished(self):
        self.check()
        for name in ("c000000002.json", "c000000001.pending", self.cmd + ".pending"):
            other = self.root / name
            other.write_bytes(self.evidence.read_bytes())
            with self.assertRaises(ValueError):
                self.check()
            other.unlink()
        self.evidence.unlink()
        with self.assertRaises(ValueError):
            checked_payment_index(self.public, self.session, {self.cmd})
        checked_payment_index(self.public, {}, set())
        checked_payment_seal(self.public, {}, {}, self.event, self.sha, self.digest)

    def test_contract_and_frozen_command(self):
        for row in (self.decision, self.session):
            for value in (0, True, 2, None):
                row["paid_check_version"] = value
                with self.assertRaises(ValueError):
                    self.check()
            row["paid_check_version"] = 1
        self.event["action"]["id"] = 0
        with self.assertRaises(ValueError):
            self.check()
        self.event["action"]["id"] = 2
        self.decision["command_id"] = "c000000002"
        with self.assertRaises(ValueError):
            self.check()

    @unittest.skipUnless("TDDE_PAID_CHECK" in os.environ, "Julia payment receipt")
    def test_julia(self):
        row = json.loads(Path(os.environ["TDDE_PAID_CHECK"]).read_bytes())
        self.evidence.write_text(json.dumps(row["seal"]))
        self.decision, self.event = row["decision"], row["event"]
        self.digest = hashlib.sha256(row["check"].encode()).hexdigest()
        self.check()
        self.digest = hashlib.sha256((row["check"]+" ").encode()).hexdigest()
        with self.assertRaises(ValueError):
            self.check()
