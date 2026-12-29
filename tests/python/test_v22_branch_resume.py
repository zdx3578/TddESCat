"""The original game can only enter the read-only branch."""
import json
import unittest
from unittest.mock import patch

from tests.bench import v22_branch_resume as continuation


class ImmutablePrefix(unittest.TestCase):
    def test_preserved_title_has_no_sdk_argument(self):
        from inspect import signature
        self.assertEqual(list(signature(continuation.preserved).parameters),["submit","branch","known","source","wire"])
        original = json.loads(continuation.RECORD.read_bytes())
        self.assertEqual(original["cohort"][0],continuation.INTERRUPTED)
        self.assertNotIn(continuation.INTERRUPTED,original["cohort"][1:])

    def test_no_recovery_without_seal(self):
        for mode,bundle in (("collect",True),("inspect",True),("review",True)):
            with self.subTest(mode=mode):
                with self.assertRaises(ValueError):
                    continuation.run(mode,None,None,None,None,None,bundle=bundle)
        with patch.object(continuation,"file_digest",return_value="replacement"):
            with self.assertRaises(ValueError):
                continuation.signature({},continuation.RECORD.parent)

    def test_cannot_change_candidates_or_policy(self):
        original = json.loads(continuation.RECORD.read_bytes())
        altered = dict(original["code"])
        altered[continuation.FIX] = continuation.PATCH
        altered["tests/bench/v22_branch_transfer.py"] = "different policy"
        with patch.object(continuation,"code",return_value=altered), patch.object(
                continuation,"file_digest",return_value=continuation.IDENTITY):
            with self.assertRaisesRegex(ValueError,"source change"):
                continuation.signature(original,continuation.RECORD.parent)
