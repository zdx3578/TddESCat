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
