"""A caller cannot downgrade a missing-reader obligation while retaining a method version."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts.v22_receipts import inspect

# Parent, two independent development lines, then the first combined producer.
BUILDS = (
    ("dedf85c4ae53b80475d1b4fb1290bbe374d41a76",
     "56cd91b740ed375aa0051de592008a121fdc9af6197db3bfa4ddeca0ced52419", False, False),
    ("118225bf97a6d5442955d5eda436d43c8283d7c7",
     "a0b5260dda84eded067f5b74a1cf0d8cb22bd76ebd1f5f402d903752b25e86b9", True, False),
    ("3c05df566c2a0375191b86f5ffaa1c9ab9fe7fa7",
     "9dab82df34824ffb5d879477f10f9f587232e4393159829d735e2455d5db293b", False, True),
    ("fafa76bc2b1b8f0c425595236350ac3f6a824915",
     "46e03d9c414e6351b0894199471e0e5623bb1ca6827994a204d4d207446df99c", True, True),
)


class ReachedLedger(Exception):
    pass


class ReceiptContracts(TestCase):
    def configure(self, root, commit, source, fibre, *, frozen=False):
        pin = dict(implementation_status="verified", solver_source_sha256=source, implementation_commit=commit,
                   learning_build=dict(source_sha256=source))
        session = dict(frozen=frozen)
        if fibre:
            session["fibre_invention_version"] = int(not frozen)
        (root/"supervision.json").write_text(json.dumps(pin))
        (root/"learning").mkdir(exist_ok=True)
        (root/"learning"/"session.json").write_text(json.dumps(session))

    def test_all_combinations_bound_before_opening_the_first_decision(self):
        with TemporaryDirectory() as home, patch("scripts.v22_receipts.ProjectionLedger", side_effect=ReachedLedger):
            root = Path(home)
            for commit, source, available, fibre in BUILDS:
                with self.subTest(build=commit):
                    self.configure(root, commit, source, fibre)
                    strict = dict(strict_regions=True, strict_projection=True, strict_availability=available)
                    for name, value in strict.items():
                        for fake in (not value, int(value), None):
                            args = dict(strict, **{name: fake})
                            self.assertRaisesRegex(ValueError, "reader contract", inspect, root, root/"wrong", **args)
                            self.assertFalse((root/"wrong").exists())
                    self.assertRaises(ReachedLedger, inspect, root, root/commit, **strict)
                    self.configure(root, commit, source, not fibre)
                    self.assertRaisesRegex(ValueError, "method session", inspect, root, root/"wrong", **strict)
                    self.assertFalse((root/"wrong").exists())
                    self.configure(root, commit, source, fibre, frozen=True)
                    self.assertRaises(ReachedLedger, inspect, root, root/(commit+"-frozen"), **strict)

    def test_source_hash_cannot_move_between_builds(self):
        with TemporaryDirectory() as home:
            root = Path(home)
            self.configure(root, BUILDS[-1][0], BUILDS[1][1], True)
            self.assertRaisesRegex(ValueError, "changed ordered-reader source", inspect, root, root/"wrong")
            self.assertFalse((root/"wrong").exists())
