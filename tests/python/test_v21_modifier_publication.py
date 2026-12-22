"""Replay real Julia modifier windows and reject premature or fabricated edits."""
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v19_discovery import checked_transfers
from scripts.v21_cover_modifiers import program
from scripts.v21_generator_ledger import check_transition, logical_ledger
from scripts.v21_generator_lineage import original
from scripts.v21_modifier_publication import account_execution, pending_modifier, state, verify_record
from tests.bench.v14_computation_process import digest


class ModifierStateTests(unittest.TestCase):
    def test_bind_to_prior_program_and_drop_descendants(self):
        parent = original()
        ledger = {}
        for i, steps in enumerate((["first"], ["first", "only"])):
            active = state(parent, ledger, set())
            child, uid = program(steps), str(i)
            entry = dict(id=uid, reads=[uid], status="comparison", basis=digest(active["active"]),
                         sequence=3*i, next=child)
            ledger["edit/"+uid] = entry
            self.assertIs(pending_modifier(active, ledger, set()), entry)
            self.assertIsNone(pending_modifier(active, ledger, {uid}))
            ledger["installed/"+uid] = dict(id=uid, reads=[uid], status="adopted", sequence=3*i+1,
                                             definition=child["definition"], groups=[uid])
        for blocked, expected in ((set(), ["0", "1"]), ({"0"}, []), ({"1"}, ["0"])):
            self.assertEqual(state(parent, ledger, blocked)["active"]["claims"], expected)
        self.assertFalse(state(dict(parent, claims=["other"]), ledger, set())["active"]["claims"])
        ledger["installed/1"]["definition"] = "tamper"
        with self.assertRaises(ValueError):
            state(parent, ledger, set())


@unittest.skipUnless(os.getenv("TDDE_MODIFIER_CASE"), "requires the paired Julia publication run")
class ModifierPublicationTests(unittest.TestCase):
    def setUp(self):
        self.case = json.loads(Path(os.environ["TDDE_MODIFIER_CASE"]).read_bytes())

    def replay(self):
        counts = Counter()
        prior = {}
        for row in self.case["receipts"]:
            ev, ref = row["event"], row["ref"]
            before, after = row["before"], row["after"]
            self.assertEqual(before, prior)
            invalid = set(row["invalid"])
            ticket = dict(version=1, event=ev["event_id"], source=ref, results=row["results"],
                          before=digest(before), after=digest(after))
            if before.get("cursor") != ref:
                record = self.case["records"][ref]
                report = verify_record(record, original(), logical_ledger(before), invalid, totals=counts)
                menu = record["discovery"]["menu"]
                checked_transfers(menu["problems"], menu["methods"], [], 5, generator=original()["generator"]["body"],
                                  modifier=report["active"]["program"])
                account_execution(counts, record["discovery"])
            check_transition(before, after, ticket, ref, ev["event_id"], ev["sequence"], invalid,
                             self.case["records"].__getitem__, self.case["groups"], ev["version_refs"]["game"])
            prior = after
        return counts

    def test_five_real_searches_and_rollback(self):
        counts = self.replay()
        self.assertEqual((counts["windows"], counts["comparisons"], counts["descendants"]), (5, 2, 1))
        self.assertEqual((counts["prior_supplied"], counts["revised_supplied"], counts["restored_supplied"]), (4, 1, 4))
        self.assertEqual((counts["primary_calls"], counts["direct_returns"], counts["matching_solution"]), (6, 2, 0))

    def test_reject_corrupt_proof_and_calls(self):
        saved = self.case
        for window, path, val in (
                (1, ["evidence", "roots", 1, "trials", 0, "accepted"], True),
                (1, ["permission"], "adopted"),
                (2, ["trial", "arms", 1, "allocated"], -1),
                (2, ["trial", "target", "groups"], ["e1-1"]),
                (3, ["active", "claims"], []),
                (3, ["scope", "game"], "other"),
                (4, ["trial", "arms", 1, "solves"], 1),
                (5, ["price", "lookup", "elapsed_ns"], True)):
            with self.subTest(window=window, path=path):
                self.case = deepcopy(saved)
                target = self.case["records"]["w"+str(window)]["discovery"]["modifier"]
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = val
                with self.assertRaises(ValueError):
                    self.replay()
        for path, val in ((["edit", "retained"], 2), (["edit", "emit"], True), (["inner"], []),
                          (["inner", 0, "elapsed_ns"], False), (["inner", 0, "answer", "selected"], [2])):
            with self.subTest(path=path):
                self.case = deepcopy(saved)
                methods = self.case["records"]["w3"]["discovery"]["menu"]["methods"]
                calls = methods[0]["audit"]["execution"]["calls"]
                target = next(c for c in calls if c["mode"] == "modified")
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = val
                with self.assertRaises(ValueError):
                    self.replay()

    def test_reject_premature_and_changed_ledger(self):
        self.case["receipts"][1]["event"]["sequence"] = 10
        with self.assertRaises(ValueError):
            self.replay()
        self.case["receipts"][1]["event"]["sequence"] = 11
        saved = self.case["receipts"][1]["after"]
        key = next(k for k in saved if k.startswith("installed/"))
        saved[key] = json.dumps(dict(json.loads(saved[key]), groups=[]))
        with self.assertRaises(ValueError):
            self.replay()

    @unittest.skipUnless(os.getenv("TDDE_MODIFIER_CASE_V2"), "requires the paired Julia version 2 publication")
    def test_selected_unresolved_branch_and_three_generations(self):
        self.case = json.loads(Path(os.environ["TDDE_MODIFIER_CASE_V2"]).read_bytes())
        counts = self.replay()
        self.assertEqual((counts["windows"], counts["comparisons"], counts["descendants"]), (7, 3, 2))
        if "factors" in self.case["records"]["w1"]["discovery"]:
            self.assertEqual(counts["factor_tasks"], 14)
            self.assertEqual((counts["factor_partial"], counts["factor_complete"]), (6, 0))
            self.assertGreater(counts["factor_paid_ns"], counts["factor_primary_ns"])
        self.assertEqual((counts["prior_solves"], counts["revised_solves"], counts["restored_solves"]), (3, 1, 3))
        self.assertEqual((counts["primary_calls"], counts["direct_returns"], counts["accepted_calls"]), (16, 12, 10))
        self.assertEqual((counts["accepted_unseparated"], counts["accepted_direct"]), (10, 10))
        saved = self.case
        for window, path, val in (
                (1, ["version"], 1),
                (1, ["evidence", "roots", 0, "row", "call"], 1),
                (2, ["trial", "arms", 0, "solves"], 0),
                (2, ["trial", "arms", 1, "edit", "retained"], 1),
                (3, ["active", "program", "body", "steps"], ["first"]),
                (4, ["trial", "target", "columns"], [])):
            with self.subTest(window=window, path=path):
                self.case = deepcopy(saved)
                target = self.case["records"]["w"+str(window)]["discovery"]["modifier"]
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = val
                with self.assertRaises(ValueError):
                    self.replay()
