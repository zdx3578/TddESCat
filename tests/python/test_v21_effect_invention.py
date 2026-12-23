import copy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_effect_invention import (
    InventionAudit, columns, emitted_rows, least_cover, PORTS, validate_route, examples,
)


class GeneratedPhaseTests(unittest.TestCase):
    def test_shared_cost_and_partition(self):
        self.assertEqual(least_cover(((5, 10), (6, 13))), [5, 6])
        sites, rows = columns([[1, 2, 1], [0, 1, 1]], 1, [p["p"] for p in PORTS[4:]])
        data = dict(zip(sites, rows, strict=True))
        self.assertEqual(data[2, 1], (4, 2, 1, 0, 0, 2, 1, 0, 2, 1, 0))
        self.assertEqual(data[0, 0], (4, 0, 0, 2, 1, 1, 0, 0, 2, 0, 2))

    def test_contested_writes_are_not_successes(self):
        part = dict(cells=[[0, 0, 1]], definition="r", value=2)
        result = emitted_rows([[1]], None, [part, dict(part, definition="other", value=3)])
        self.assertFalse(result["full"])
        self.assertFalse(result["writes"])
        self.assertEqual(result["conflicts"][0]["options"][1]["proof"], ["other/1"])

    def test_disallowed_dispatch_and_confirmation_group(self):
        audit = InventionAudit()
        old = dict(event="a", before="start")
        audit.live["x"] = dict(sources=[old, dict(event="b", before="a")],
                               path=dict(sources=["a", "b", "start"]), program=dict(paths=[]))
        audit.groups = dict(a="a", b="b", c="b")
        result = audit.graduate(dict(event_id="c", before_ref="other"),
                                [dict(definition="x", status="supported")])
        self.assertEqual(result[0]["status"], "not_independent")
        self.assertFalse(audit.admitted)
        with self.assertRaises(ValueError):
            audit.verify(dict(frozen=False, effect_invention_version=1), {}, {}, {}, None, None)

    def test_missing_counterexample(self):
        frames = [(None, None, [[1, 1]], [[[1, 2]]]), (None, None, [[1, 1]], [[[1, 1]]])]
        n, data = examples(frames, 0, 1)
        with self.assertRaisesRegex(ValueError, "Dropped"):
            validate_route(dict(locations=n, distinct=2, ambiguous=0, value=2), n, data)

    @unittest.skipUnless(os.getenv("TDDE_INVENTION"), "Requires original public pixels and phase report")
    def test_original_does_not_trust_targets(self):
        from tests.bench.v21_effect_invention import review
        original, report = os.environ["TDDE_INVENTION"].split(":")
        image = json.loads(Path(report).read_bytes())[0]
        result = review(Path(original), image)
        self.assertGreater(result["recursive_used"], 0)
        self.assertEqual(result["changed"], result["outside"] + result["correct"] + result["wrong"])
        for edit in ("guard", "cells", "admission"):
            altered = copy.deepcopy(image)
            for row in altered["rows"]:
                g = row["judgment"]["generation"]
                if edit == "guard" and g["accepted"]:
                    g["accepted"][0]["program"]["guards"][0]["origins"].append(42)
                    break
                if edit == "admission" and any("admission" in a for a in g["decisions"]):
                    next(a["admission"] for a in g["decisions"] if "admission" in a)["group"] = "foreign"
                    break
                if edit == "cells" and row["decision"]["menu"]["calls"]:
                    row["decision"]["menu"]["calls"][0]["response"]["trace"]["parts"][0]["cells"].append([1, 2, 1])
                    break
            with self.assertRaises(ValueError):
                review(Path(original), altered)
