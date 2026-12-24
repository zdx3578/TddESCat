from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_range_encoding import compare_bindings, observations, verify_encodings


class RangeAudit(unittest.TestCase):
    def test_independent_proofs_and_permutation(self):
        rows = [dict(j=1, name="a", digest="x", pattern=[None, None], encodings=0, bytes=6),
                dict(j=2, name="b", digest="y", pattern=["t", None], encodings=2, bytes=27)]
        run = dict(records=[dict(rows[0], comparisons=0, comparison_bytes=0),
                            dict(rows[1], comparisons=2, comparison_bytes=21)],
                   prices=[dict(materialize=page, rep=r, fused=f, ns=90, bytes=42, compile_ns=0,
                                rows=2 if page else 0)
                           for page in (False, True) for r in range(1, 7)
                           for f in ((False, True) if r % 2 else (True, False))])
        checks = verify_encodings(rows, run)
        self.assertEqual(checks["counts"]["bytes"], 33)
        self.assertEqual(len(checks["medians"]), 4)
        for target, field, value in (("records", "digest", "z"), ("records", "encodings", 3),
                                     ("records", "comparisons", 0), ("records", "bytes", 29),
                                     ("prices", "fused", False), ("prices", "compile_ns", True),
                                     ("prices", "rows", 1), ("prices", "ns", -5)):
            variant = deepcopy(run)
            variant[target][1][field] = value
            with self.assertRaises(ValueError):
                verify_encodings(rows, variant)
        for kind in ("prices", "records"):
            variant = deepcopy(run)
            variant[kind].pop()
            with self.assertRaises(ValueError):
                verify_encodings(rows, variant)
        with self.assertRaises(ValueError):
            verify_encodings(rows[::-1], run)


ISSUED = os.environ.get("TDDE_V21_ISSUED_TERMS")


@unittest.skipUnless(ISSUED, "No issued membership pairs mounted")
class BindingAudit(unittest.TestCase):
    def test_receipt_and_volume(self):
        public, path = map(Path, ISSUED.split(os.pathsep))
        original = json.loads(path.read_bytes())
        rows = list(observations(public))
        self.assertTrue(rows and all(r["bytes"] > 0 for r in rows))
        self.assertEqual(len(rows), 4*sum(r["name"].startswith("color-") and r["pattern"][0] is None
                                          for r in rows))
        variant = deepcopy(original)
        variant["component_key_version"] = variant.get("component_key_version", 0) + 1
        with self.assertRaisesRegex(ValueError, "component proof"):
            compare_bindings(original, variant)
        same = compare_bindings(original, original)
        self.assertEqual(same["terms"]["distinct"], len(set(original["bindings"])))
        for side, key in (("direct", "result"), ("pull", "work")):
            variant = deepcopy(original)
            entry = next(iter(variant["repeated"].values()))
            entry[side][key]["extraneous"] = True
            with self.assertRaisesRegex(ValueError, "Changed answer"):
                compare_bindings(original, variant)
