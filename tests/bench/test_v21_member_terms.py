from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_member_terms import member_dictionary, parse_guard, tasks, verify_physical

ISSUED = os.environ.get("TDDE_V21_ISSUED_TERMS")


class MemberTerms(unittest.TestCase):
    def test_reject_noncanonical_source(self):
        call = "(op_" + "1"*64 + " $0)"
        self.assertEqual(parse_guard(call)["args"], [dict(kind="Param", index=0)])
        for text in (call + " $0", call[:-1], call.replace("$0", "$1"), call.replace("op_", "fake_"),
                     call.replace(" $", "  $"), ""):
            with self.assertRaises(ValueError):
                parse_guard(text)


@unittest.skipUnless(ISSUED, "No issued membership pairs mounted")
class PaidTerms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.public, receipt = map(Path, ISSUED.split(os.pathsep))
        cls.reference = json.loads(receipt.read_bytes())
        with (cls.public / "learning/execution.jsonl").open() as stream:
            cls.rows = [r for line in stream if '"member_activity"' in line
                        for r in json.loads(line)["member_activity"] if r["kind"] == "comparison"]
        cls.seen = tasks(cls.public, cls.reference, cls.rows)

    def test_receipts_include_duplicate_uses(self):
        result = verify_physical(self.reference, self.seen)
        self.assertEqual(len(self.rows), len(self.reference["bindings"]))
        self.assertGreater(len(self.rows), len(self.seen))
        self.assertGreater(result["terms_count_guards"], 0)
        self.assertLess(result["terms_count_guards"], len(self.seen))

    def test_lost_or_rebound_task(self):
        changed = dict(self.reference, bindings=self.reference["bindings"][1:])
        with self.assertRaises(ValueError):
            tasks(self.public, changed, self.rows)
        for field in ("job", "signature_hash", "library_hash"):
            with self.assertRaises(ValueError):
                member_dictionary(self.public, dict(self.reference, **{field: "bad"}), [])

    def test_corrupt_original_truth(self):
        item = deepcopy(self.rows[0])
        item["direct"]["result"]["verdict"] = "unknown"
        with self.assertRaises(ValueError):
            tasks(self.public, self.reference, [item, *self.rows[1:]])

    def test_repeated_route_proof_and_charge(self):
        label = next(iter(self.seen))
        for path, value in ((["first"], self.reference["terms"][label]["first"]),
                            (["pull", "work", "handler", "examined"], -1),
                            (["direct", "compile_ns"], False),
                            (["direct", "result", "witness"], "witness-"+"0"*64),
                            (["pull", "result", "verdict"], "unknown"),
                            (["pull", "work", "handler", "deliveries"], True)):
            sample = deepcopy(self.reference["repeated"][label])
            changed = dict(self.reference, repeated={**self.reference["repeated"], label: sample})
            node = sample
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = value
            with self.assertRaises(ValueError):
                verify_physical(changed, self.seen)
