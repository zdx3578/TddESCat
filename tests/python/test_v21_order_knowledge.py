from collections import Counter, defaultdict
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.v21_order_knowledge import _dataset, _manifest, _next, _pay, score_role, verify_study
from scripts.v21_order_transfer import Role, Sample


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

    def test_unconfirmed_action_is_observed_but_cannot_teach_or_withdraw(self):
        role = Role((2, 2), "role", (None,) * 6, frozenset({(2, 2)}))
        rows = {role.site: Sample("two", "root", "event", role, "retained")}
        offer = dict(root="root", action=dict(id=1), claims=[dict(
            key=role.key, site=role.site, external="replaced", combined="replaced",
            conflict=False, question=None, baseline=dict(groups=[], value=None))],
            frozen=dict(proposals=[dict(expected="replaced", status="probe", hypotheses=[
                dict(withdrawn=[], value="replaced", address="prior")])]))
        for group in (None, "other", "event"):
            local, revoked = defaultdict(list), defaultdict(set)
            with patch("scripts.v21_order_knowledge._group", return_value=group):
                result = _pay(None, offer, rows, local, revoked, defaultdict(Counter), Counter())
            self.assertEqual(result["results"][0]["value"], "retained")
            self.assertEqual(result["confirmation"], group == "event")
            self.assertEqual(bool(local), group == "event")
            self.assertEqual(dict(revoked), {"prior": {"event"}} if group == "event" else {})
            self.assertEqual(result["reviews"][0]["result"], "conflict" if group == "event" else "unread")

    def test_ambiguous_or_missing_history_policy(self):
        for bad in (1, True, "2", None, 2.0, 3):
            row = dict(inputs=2, limit=1, kind="training", elapsed_ns=1, allocated=1, version=bad)
            with self.assertRaisesRegex(ValueError, "training scope"):
                verify_study([None, None], 1, iter([json.dumps(row)]))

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
        sources = _dataset(paths, limit, json.loads(rows[0]).get("version", 1))
        with patch("scripts.v21_order_knowledge._dataset", return_value=sources):
            result = verify_study(paths, limit, iter(rows))
        self.assertEqual(len(result["folds"]), len(paths))
        self.assertEqual(result["version"], json.loads(rows[0]).get("version", 1))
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
