from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_join_replay import checked_receipts, extract, join, key, replay, verify


class NestedJoin(unittest.TestCase):
    def test_alternative_paths_and_unresolved_absence(self):
        roles = {("a", "b"): "ab", ("a", "c"): "ac", ("b", "d"): "bd", ("c", "d"): "cd"}
        layouts = [dict(shared=[[1, 0]], output=output, distinct=[]) for output in ([0, 3], [0])]
        source = (roles, "closed")
        for pigments in ({}, {("d", 1): "d1"}):
            target, stages = replay(["scope"], "a", source, (pigments, "selected"), layouts)
            self.assertEqual(target, ("a", "d"))
            self.assertEqual([s["path"] for s in stages[:5]], [True, True, False, False, True])
            self.assertEqual([s["read"] for s in stages[:5]], [bool(pigments)]*2+[False, False, bool(pigments)])
            self.assertIsNone(stages[1]["outer"]["completion"])
            self.assertIsNotNone(stages[0]["outer"]["completion"])
        sparse = dict(roles)
        sparse.pop(("a", "c"))
        table, pairs, groups = join(["scope"], (sparse, None), source, layouts[0])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(table[0][target], groups[target][0][-1])
        self.assertIsNone(table[1])

    def test_binding_and_projection_are_type_strict(self):
        expected = dict(stage="last", inner=dict(pairs=1), outer=dict(pairs=0), subject=False, read=False, path=True)
        cost = dict(ns=1, bytes=0)
        actual = dict(expected, routes=[["index", "scan"], ["empty_input"]], flat=cost, maintained=cost, bound=cost)
        inputs = dict(cases=[dict(request="a", stages=[expected])])
        result = dict(source="original", cases=[dict(request="a", results=[actual])])
        self.assertEqual(verify("original", inputs, result)["stages"], 1)
        for change in (dict(subject=0), dict(inner=dict(pairs=0)), dict(path=False),
                       dict(routes=[["empty_input"], ["empty_input"]]), dict(bound=dict(ns=True, bytes=0))):
            broken = deepcopy(result)
            broken["cases"][0]["results"][0].update(change)
            with self.assertRaises(ValueError):
                verify("original", inputs, broken)
        with self.assertRaises(ValueError):
            verify("original", dict(cases=inputs["cases"]*2), dict(result, cases=result["cases"]*2))
        with self.assertRaises(ValueError):
            verify("substitution", inputs, result)

    @unittest.skipUnless(os.environ.get("TDDE_JOIN_REPLAY"), "native two-edge replay not mounted")
    def test_public_pairs_and_live_retractions(self):
        public, source, output = map(Path, os.environ["TDDE_JOIN_REPLAY"].split(os.pathsep))
        data = extract(public)
        raw = source.read_bytes()
        self.assertEqual(key(json.loads(raw)), key(data))
        results = json.loads(output.read_bytes())
        identity = sha256(raw).hexdigest()
        total = verify(identity, data, results)
        stats = data["stats"]
        self.assertEqual(total["stages"], 8*stats["unique"])
        self.assertGreater(stats["empty"], 0)
        self.assertGreater(stats["subject_preserved"], 0)
        self.assertGreater(stats["subject_lost"], 0)
        audit = checked_receipts(Path(str(output)+".receipts"), data, results)
        self.assertEqual(audit["initial"]+audit["incremental"], 2*total["stages"])
        self.assertEqual(audit["invalid_output_rows"]+audit["unread_sources"], 0)
        self.assertGreater(audit["carried"], 0)
        changed = deepcopy(results)
        changed["cases"][0]["results"][0]["inner"]["pairing"] = "foreign"
        with self.assertRaisesRegex(ValueError, "Changed witnesses"):
            verify(identity, data, changed)
        results["cases"].reverse()
        with self.assertRaisesRegex(ValueError, "substituted request"):
            verify(identity, data, results)
