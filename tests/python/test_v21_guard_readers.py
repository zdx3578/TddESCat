"""Rebuild original numerical guards before joining the independently published reader."""

from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_generator_ledger import logical_ledger
from scripts.v21_guard_readers import check_guard_budget, first_guard, request, verify_receipt


SESSION = dict(frozen=False, receipt_guard_version=1, cover_reader_version=1, recursive_discovery_version=7)


def frames():
    before = dict(game_id="g", state="NOT_FINISHED", guid="s", levels_completed=0,
                  frame=[[[5, 0], [5, 0], [5, 0], [0, 5]]])
    after = dict(before, frame=[[[1, 0], [2, 0], [2, 0], [0, 3]]])
    return before, after


def observed(event, check, a, b, *, isolated=False):
    decision = dict(receipt_guard_version=1)
    if isolated:
        decision["isolated_probe"] = {}
    return request(SESSION, decision, check, event, a, b)


class GuardReaders(unittest.TestCase):
    def test_guard_scope(self):
        bounded = dict(max_ordinary_actions=32)
        check_guard_budget(bounded, SESSION)
        check_guard_budget(bounded, dict(SESSION, reader_derivation_version=1))
        for unexpected in (False, True, 0, 2):
            with self.assertRaisesRegex(ValueError, "fold search"):
                check_guard_budget(bounded, dict(SESSION, reader_derivation_version=unexpected))
        check_guard_budget({}, dict(SESSION, receipt_guard_version=0))
        check_guard_budget(bounded, dict(SESSION, frozen=True, receipt_guard_version=0))
        check_guard_budget(bounded, {})
        for cfg in ({}, dict(max_ordinary_actions=True), dict(max_ordinary_actions=0),
                    dict(bounded, frozen_evaluation=True)):
            with self.assertRaisesRegex(ValueError, "budget"):
                check_guard_budget(cfg, SESSION)
        for version in (0, True, 2):
            with self.assertRaisesRegex(ValueError, "budget"):
                check_guard_budget(bounded, dict(SESSION, receipt_guard_version=version))

    def test_scope_and_earliest_conflict(self):
        a, b = frames()
        self.assertEqual(first_guard(a, b), (dict(phase=1, anchor=1, fields=["y"]), [2, 3, 4]))
        self.assertIsNone(first_guard(a, dict(b, frame=[[[1, 0], [2, 0]]])))
        self.assertIsNone(first_guard(a, a))
        self.assertIsNone(first_guard(dict(a, frame=[[[5, 5], [5, 5]]]), dict(b, frame=[[[1, 2], [2, 3]]])))
        event = dict(before_ref="u", event_id="v", sequence=23, action=dict(id=1))
        with self.assertRaisesRegex(ValueError, "Missing numerical"):
            observed(event, {}, a, b)
        with self.assertRaisesRegex(ValueError, "Unexpected guard"):
            observed(event, dict(receipt_guard={}), a, b, isolated=True)
        self.assertIsNone(observed(event, {}, a, dict(b, levels_completed=1)))
        with self.assertRaisesRegex(ValueError, "protocol"):
            request(SESSION, dict(receipt_guard_version=True), {}, event, a, b)

    @unittest.skipUnless(os.getenv("TDDE_RECEIPT_GUARD"), "native ledger and original guard")
    def test_independent_source_group_and_withdrawal(self):
        data = json.loads(Path(os.environ["TDDE_RECEIPT_GUARD"]).read_bytes())
        ledger, groups = logical_ledger(data["ledger"]), data["groups"]
        event = dict(before_ref="u", event_id="v", sequence=23, action=dict(id=1))
        q = observed(event, data["window"], *frames())

        def replay(row=q, prior=ledger, invalid=(), origins=groups):
            return verify_receipt(row, prior, set(invalid), origins, data["records"].__getitem__)

        paid = replay()
        self.assertEqual(paid["rows"], 3)
        self.assertEqual(paid["groups"], ["u", "v"])
        lost = dict(q, report=None)
        with self.assertRaisesRegex(ValueError, "Missing"):
            replay(lost)
        for uid in (paid["claim"], paid["record"], paid["claimed"], paid["reader"], paid["method"], "pre-d", "f"):
            self.assertIsNone(replay(lost, invalid=[uid]))
            with self.assertRaisesRegex(ValueError, "withdrawn"):
                replay(invalid=[uid])
        for g in ("u", "f", "now21"):
            with self.assertRaisesRegex(ValueError, "overlapping"):
                replay(origins=dict(groups, v=g))
        wrong = deepcopy(data["window"])
        wrong["receipt_guard"]["rows"] = 2
        with self.assertRaises(ValueError):
            observed(event, wrong, *frames())
        for k, changed in (("elapsed_ns", -1), ("supplied", 3), ("reader", "foreign"), ("method", "replacement")):
            with self.assertRaises(ValueError):
                replay(dict(q, report={**q["report"], k: changed}))
        with self.assertRaisesRegex(ValueError, "withdrawn"):
            replay(dict(q, sequence=21))

    @unittest.skipUnless(os.getenv("TDDE_REAL_GUARD"), "independent replay of paid raw edits")
    def test_whole_trajectory(self):
        raw, prior, output = [json.loads(Path(p).read_bytes()) for p in os.environ["TDDE_REAL_GUARD"].split(":")]
        results = {r["event"]: r for r in output}
        self.assertEqual(len(results), len(output))
        ledger = {}
        receipts = iter(prior["receipts"])
        nxt = next(receipts, None)
        groups, records = prior["groups"], prior["records"]
        delivered = []
        for x, y in zip(raw, raw[1:]):
            if "check" not in y:
                continue
            e = y["event"]
            while nxt and nxt["event"]["sequence"] < e["sequence"]:
                self.assertEqual(logical_ledger(nxt["before"]), ledger)
                ledger = logical_ledger(nxt["after"])
                nxt = next(receipts, None)
            actual = results.pop(e["event_id"], None)
            check = y["check"].copy()
            if actual and actual["trial"]["delivered"]:
                check["receipt_guard"] = actual["trial"]["delivered"]
            q = observed(e, check, x["after"], y["after"], isolated=y["isolated"])
            if not q:
                continue
            self.assertEqual(actual["target"], q["target"])
            paid = verify_receipt(q, ledger, set(), groups, records.__getitem__)
            if paid:
                self.assertEqual(len(actual["omit"]), 3)
                for item in actual["omit"]:
                    self.assertIsNone(item["delivered"])
                    missing = dict(q, report=None)
                    self.assertIsNone(verify_receipt(missing, ledger, {item["uid"]}, groups, records.__getitem__))
                delivered.append(paid)
        self.assertFalse(results)
        self.assertTrue(delivered)
        self.assertEqual(len(delivered), len({r["target"] for r in delivered}))
        self.assertTrue(all(r["rows"] > r["supplied"] for r in delivered))
