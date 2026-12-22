from collections import Counter
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.v21_order_knowledge import _dataset, _manifest, _next, score_role, verify_study


class OrderKnowledgeTests(unittest.TestCase):
    def test_no_experience_no_permission(self):
        manifest, catalog = _manifest("one-a", {"one": {}, "two": {}}, {"one": 10, "two": 3}, {"one": 9, "two": 7})
        self.assertEqual((manifest["missing"], manifest["repeated"]), (3, 7))
        self.assertIsNone(manifest["prior"])
        self.assertIsNone(manifest["receipt"])
        self.assertFalse(catalog)
        self.assertEqual([manifest[k]["body"]["purpose"] for k in ("program", "theorem", "advice")],
                         ["computation", "deduction", "question"])

    def test_abstention_and_change(self):
        scores = Counter()
        for val, pred in [(None, "retained"), ("partial", None), ("partial", "replaced"),
                          ("retained", "partial"), ("replaced", "retained"), ("partial", "partial")]:
            score_role(scores, val, pred)
        self.assertEqual((scores["questions"], scores["readable"], scores["answered"]), (6, 5, 4))
        self.assertEqual((scores["changes"], scores["correct_change"], scores["abstain_changed"]), (4, 1, 1))
        for key in ["false_change", "wrong_change_class", "missed_change"]:
            self.assertEqual(scores[key], 1)

    def test_invalid_cost(self):
        for bad in (True, -1, 0.5):
            stream = io.StringIO(json.dumps(dict(kind="before", trial={}, price=dict(allocated=bad, elapsed_ns=1))))
            with self.assertRaisesRegex(ValueError, "price"):
                _next(stream, "before", "trial", Counter())

    @unittest.skipUnless(os.getenv("TDDE_ORDER_STUDY") and os.getenv("TDDE_ORDER_INPUTS"), "needs paid order prefixes")
    def test_cross_language_whole_ledger(self):
        paths = sorted(Path(os.environ["TDDE_ORDER_INPUTS"]).glob("*/*/public"))
        rows = Path(os.environ["TDDE_ORDER_STUDY"]).read_text().splitlines()
        limit = json.loads(rows[0])["limit"]
        sources = _dataset(paths, limit)
        with patch("scripts.v21_order_knowledge._dataset", return_value=sources):
            result = verify_study(paths, limit, iter(rows))
        self.assertEqual(len(result["folds"]), len(paths))
        self.assertGreater(result["counts"]["fresh"], 0)
        self.assertGreater(result["counts"]["questions"], 0)
        self.assertEqual(result["counts"]["fresh"], result["scores"]["fresh_combined"]["questions"])
        for index, field, error in [(1, "manifest", "source identity"), (2, "trial", "permission"),
                                    (3, "settlement", "measurement")]:
            forged = json.loads(rows[index])
            forged[field]["authority"] = "world"
            ledger = rows[:index] + [json.dumps(forged)]
            with patch("scripts.v21_order_knowledge._dataset", return_value=sources):
                with self.assertRaisesRegex(ValueError, error):
                    verify_study(paths, limit, iter(ledger))
