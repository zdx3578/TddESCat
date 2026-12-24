from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_profile_withdrawal import check, expected


SOURCE = os.environ.get("TDDE_V21_PROFILE_CUTS")


@unittest.skipUnless(SOURCE, "Needs real paired queries and their detached withdrawal trials")
class ProfileCuts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        public, result = map(Path, SOURCE.split(os.pathsep))
        cls.reference = expected(public)
        cls.material = json.loads(result.read_bytes())

    def test_alias_and_independent(self):
        stats = check(self.reference, self.material)
        self.assertEqual(stats["cuts"]["independent"], stats["distinct"])
        self.assertLessEqual(stats["distinct"], stats["calls"])
        self.assertNotIn("stale_firstcolor", stats["cuts"])

    def test_changed_proofs_cannot_be_hidden_by_same_answer(self):
        for field in ("event", "edge", "firstcolor", "palette", "adjacency", "independent"):
            data = deepcopy(self.material)
            row = next((v for v in data["records"] if v["cuts"][field]), None)
            if row is None:
                continue
            cut = row["cuts"][field]
            cut["ref"] += "-another"
            with self.assertRaisesRegex(ValueError, "Different evidence"):
                check(self.reference, data)

    def test_unknown_is_not_an_empty_profile(self):
        for key in ("restored", "reopened", "independent", "firstcolor", "binding"):
            data = deepcopy(self.material)
            row = next(v for v in data["records"] if v["cuts"]["firstcolor"])
            if key == "binding":
                data["bindings"].pop()
            elif key == "restored":
                row["restored"] = None
            elif key == "reopened":
                row["cuts"]["firstcolor"]["reopened"] = ""
            elif key == "independent":
                row["cuts"][key]["answer"] = None
            else:
                row["cuts"][key]["answer"] = dict(roles=0, counts=[0]*16)
            with self.assertRaises(ValueError):
                check(self.reference, data)

    def test_known_bug_cannot_qualify(self):
        data = deepcopy(self.material)
        row = next(v for v in data["records"] if v["cuts"]["firstcolor"])
        row["cuts"]["firstcolor"]["answer"] = row["initial"]
        with self.assertRaisesRegex(ValueError, "Changed answer"):
            check(self.reference, data)
        stats = check(self.reference, data, diagnostic=True)
        self.assertEqual(stats["cuts"]["stale_firstcolor"], 1)
