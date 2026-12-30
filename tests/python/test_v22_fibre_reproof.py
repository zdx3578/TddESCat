import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v22_operational import digest
from tests.bench.v22_fibre_reproof import blocked, channel, restored
from tests.bench.v22_fibre_sdk import seed


class Reproof(unittest.TestCase):
    def test_blocked_counts_shared_roots_across_roles_once(self):
        removed = dict(old="m", evidence="e", calls=17)
        rows = [dict(role=role, roots=[i, "common"]) for i, role in enumerate(("a", "a", "b", "c"))]
        note = blocked(rows, removed, 22)
        self.assertEqual((note["pairs"], note["independent"], note["retired"]), (5, 0, 17))
        rows[-1]["roots"] = ["separate"]
        self.assertEqual(blocked(rows, removed, 22)["independent"], 3)

    def test_no_independent_source_no_reissue(self):
        a, b = seed()["teachers"]
        with self.assertRaises(ValueError):
            restored([a, b], [b, a], 999)
        shared = dict(b, roots=[a["test"]], test="candidate")
        with self.assertRaises(ValueError):
            restored([a, b], [shared], 999)

    def test_recovery_chooses_first_eligible_and_cannot_predate_payment(self):
        a, b = seed()["teachers"]
        # A stand-in for the withdrawn receipt. Its identifier is deliberately
        # different from both of the two real, independently verified inputs.
        prior = [a, dict(b, test="withdrawn")]
        pool = [a, dict(b, roots=[*b["roots"], "withdrawn"]), b, b]
        receipt, evidence = restored(prior, pool, b["through"])
        self.assertEqual(receipt["position"], 3)
        self.assertEqual(evidence, [a, b])
        self.assertEqual(receipt["source"], seed()["source"])
        with self.assertRaises(ValueError):
            restored(prior, pool, b["through"]-1)

    def test_stream_rejects_extra_and_wrong_questions(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            with gzip.open(root/"native.jsonl.gz", "wt") as out:
                print(json.dumps(dict(question=digest({"op": "start"}), reply=11)), file=out)
            with self.assertRaises(ValueError):
                with channel(root, True):
                    pass
            with self.assertRaises(ValueError):
                with channel(root, True) as read:
                    read(dict(op="remove"))
            with channel(root, True) as read:
                self.assertEqual(read(dict(op="start")), 11)
