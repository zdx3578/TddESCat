"""Changing one search factor must preserve every protected private source."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_method_factors import check_factors
from scripts.v21_method_pairs import checked_pair_window


def check(case):
    return check_factors(case["menu"], case["report"]["active"], case["pending"], set(),
                         case["factors"], budget=case["limit"])


class MethodFactorSession(unittest.TestCase):
    def test_require_installed_session_marker(self):
        session = dict(method_pair_version=1, recursive_discovery_version=7, method_factor_version=1)
        discovery = dict(modifier={}, menu={}, method_pair_version=1, methods=[])
        body = dict(discovery=discovery, preservation_problems=[])
        with self.assertRaises(ValueError):
            checked_pair_window(session, body)
        discovery["factors"] = {}
        checked_pair_window(session, body)
        with self.assertRaises(ValueError):
            checked_pair_window(dict(session, method_factor_version=2), body)
        discovery["factors"] = {"version": 2}
        checked_pair_window(dict(session, method_factor_version=2), body)
        with self.assertRaises(ValueError):
            checked_pair_window(session, body)
        with self.assertRaises(ValueError):
            checked_pair_window(dict(session, method_factor_version=0), body)


@unittest.skipUnless(os.getenv("TDDE_METHOD_FACTORS"), "Julia frozen converter arms required")
class MethodFactorTrials(unittest.TestCase):
    def setUp(self):
        self.cases = json.loads(Path(os.environ["TDDE_METHOD_FACTORS"]).read_text())

    def test_paired_costs_and_unmatched_arms(self):
        first, second, inherited, interrupted, singleton = map(check, self.cases)
        self.assertEqual((first["complete"], first["calls_dependent"]), (1, 1))
        self.assertEqual(first["parent_order_delta_reads"], first["candidate_order_delta_reads"])
        self.assertEqual((second["partial"], second["parent_order_missing"], second["calls_shared_problem"]),
                         (1, 1, 1))
        self.assertNotIn("interaction_reads", second)
        self.assertEqual((inherited["default_edit_delta_solves"], inherited["learned_edit_delta_solves"],
                          inherited["interaction_solves"]), (2, 1, -1))
        self.assertEqual((interrupted["complete"], interrupted["default_edit_incomplete"]), (0, 1))
        self.assertNotIn("interaction_solves", interrupted)
        self.assertEqual((singleton["calls_not_applicable"], singleton["partial"]), (1, 0))
        for totals in (first, second, inherited, interrupted, singleton):
            self.assertEqual(totals["paid_ns"], sum(totals[k] for k in
                             ("primary_ns", "peer_ns", "comparison_ns", "ablation_ns")))
            self.assertGreaterEqual(totals["comparison_ns"], totals["challenger_ns"])

    def test_interactions_follow_the_measured_order(self):
        for c in self.cases:
            totals = check(c)
            observed = [k.removeprefix("interaction_") for k in totals if k.startswith("interaction_")]
            self.assertEqual(observed, [k for k in ("reads", "work", "solves", "ns", "allocated") if k in observed])

    def test_cannot_reassign_evidence_or_impute_missing_cells(self):
        prefix = ("factors", "experiments", 0)
        parent = ("menu", "methods", 0, "audit", "order_reference")
        for i, path, value in (
                (0, ("factors", "basis"), "other"), (0, ("factors", "price", "elapsed_ns"), 0),
                (0, ("pending", "groups"), []), (0, ("factors", "observations"), []),
                (0, prefix + ("order",), "other"), (0, prefix + ("method",), "other"),
                (0, prefix + ("modifier",), "other"), (0, prefix + ("problem",), "other"),
                (0, parent + ("reads",), []), (0, parent + ("elapsed_ns",), -1),
                (0, prefix + ("reordered", "execution", "calls", 0, "answer", "deletion", 0, "source"), "x"),
                (0, prefix + ("standard", "price", "compile_ns"), True),
                (1, prefix + ("reordered",), self.cases[0]["factors"]["experiments"][0]["reordered"]),
                (2, prefix + ("standard", "execution", "calls", 0, "edit", "modifier"), "other"),
                (3, prefix + ("standard", "answer"), "invented"),
                (3, prefix + ("standard", "execution", "interrupted"), None)):
            altered = deepcopy(self.cases[i])
            pointer = altered
            for k in path[:-1]:
                pointer = pointer[k]
            pointer[path[-1]] = value
            with self.subTest(case=i, field=path), self.assertRaises(ValueError):
                check(altered)

@unittest.skipUnless(os.getenv("TDDE_MODIFIER_POOL"), "Julia same-parent comparison")
class PendingPool(unittest.TestCase):
    def setUp(self):
        self.cases = json.loads(Path(os.environ["TDDE_MODIFIER_POOL"]).read_bytes())

    def verify(self, case):
        from collections import Counter
        from scripts.v21_generator_ledger import logical_ledger
        from scripts.v21_generator_lineage import original
        from scripts.v21_modifier_publication import publish_modifier, verify_record
        totals = Counter()
        record = dict(game="game", id="target", revision=False, raw_cutoff="cut", cognition=dict(open=[]),
                      discovery=dict(modifier=case["report"], menu=case["menu"], factors=case["factors"]))
        result = verify_record(record, original(), logical_ledger(case["ledger"]), set(case["invalid"]),
                               totals=totals)
        if "registered" in case:
            from scripts.v21_generator_lineage import active_material
            before = logical_ledger(case["ledger"])
            record.update(source_sequence=10, phase="settled", frozen=False)
            record["discovery"]["generator"] = dict(active=active_material(original()))
            after, payments = dict(before), []
            publish_modifier(after, payments, before, original(), record, "window-record", "next", 11, set(case["invalid"]))
            self.assertEqual(logical_ledger(case["registered"]), after)
            self.assertEqual([p["id"] for p in payments], [result["claim"]])
        return result["claim"], totals

    def test_ineligible_earliest_cannot_block_others_or_multiply_payment(self):
        (primary, full), (renewed, cut), (only, split), (_, shared) = map(self.verify, self.cases)
        self.assertEqual([primary, renewed, only], ["first", "second", "single"])
        self.assertEqual([full["factor_pending"], full["factor_unique_programs"]], [5, 3])
        self.assertEqual([full["factor_calls_dependent"], full["factor_calls_same_execution"]], [2, 2])
        self.assertEqual(full["factor_complete"], 2)
        self.assertEqual(cut["factor_complete"], 2)
        self.assertEqual(cut["factor_calls_same_execution"], 0)
        self.assertEqual(split["factor_complete"], 2)
        self.assertEqual(shared["factor_partial"], 3)
        self.assertEqual(shared["factor_tasks"], 2)

    def test_reject_repriced_reassigned_or_unexamined_proof(self):
        for change in (lambda c: c["report"]["candidates"].pop(0),
                       lambda c: c["report"]["candidates"].reverse(),
                       lambda c: c["report"].update(claim="second"),
                       lambda c: c["report"]["candidates"][3]["calls"][0].update(owner="second"),
                       lambda c: c["factors"]["experiments"].pop(),
                       lambda c: c["factors"]["experiments"].append(c["factors"]["experiments"][0]),
                       lambda c: c["factors"].update(version=1),
                       lambda c: c["ledger"].pop("edit/never"),
                       lambda c: c.update(invalid=["first", "revoked"])):
            case = deepcopy(self.cases[0])
            change(case)
            with self.assertRaises(ValueError):
                self.verify(case)
