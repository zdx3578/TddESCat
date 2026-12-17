from collections import Counter, defaultdict
import copy
from types import SimpleNamespace
import unittest

from scripts.v14_effect_alternatives import ConfirmationGroups
from scripts.v18_numeric_cover import direct_singleton_source, singleton_guard_columns, term_proofs
from scripts.v18_numeric_dispatch import check_count_sources
from scripts.v19_source_capability import (
    check_source_capability, isolated_first_pair, record_reset_reader, reduced_training_proof, _STEPS, _stage_totals,
)
from tests.bench.v14_numeric_process import digest


class SourceCapability(unittest.TestCase):
    def setUp(self):
        self.groups = ConfirmationGroups(a="g", b="g", alias="g", c="other")
        claims = [dict(query_ref=name, reads=reads) for name, reads in
                  (("x", ["reset", "a"]), ("y", ["a", "reset"]), ("z", ["c"]))]
        self.decision = dict(source_capability_version=1, effect_declarations=claims)
        proofs = [dict(reads=["a", "reset"], group="g", status="overlap", source_groups=["g"],
                       missing=["reset"], overlap=["a"]),
                  dict(reads=["c"], group="g", status="separate", source_groups=["other"], missing=[], overlap=[])]
        evidence = dict(version=1, event="b", group="g", steps=copy.deepcopy(_STEPS),
                        requests=3, executions=2, construction_count=3, consumers={"eligibility": 1},
                        eligibility=[1, 0], setup_ns=20, service_ns=30, execution_ns=25,
                        proofs=proofs, runs=[[1, 2], [2, 1]])
        self.check = dict(event_ref="b", coverage=dict(confirmation_group="g"), source_independence=evidence,
                          effect_query_checks=[dict(query_ref=k) for k in "xyz"])

    def test_exact_ordinal_and_group_replay(self):
        result = check_source_capability(1, self.groups, "b", self.decision, self.check)
        self.assertEqual(result["direct"], dict(overlap=2, separate=1))
        self.assertEqual(result["read_sets"], 2)
        self.assertEqual(result["shared_eligibility"], 1)
        self.assertIsNone(check_source_capability(0, {}, "unused", {}, {}))

    def test_cannot_suppress_witness_or_alias_event(self):
        edits = (
            lambda e: e["proofs"][0].update(missing=[]),
            lambda e: e["proofs"][0].update(status="unknown"),
            lambda e: e["proofs"][0].update(reads=["alias", "reset"], overlap=["alias"]),
            lambda e: e["proofs"][1].update(source_groups=["g"]),
            lambda e: e["steps"][1].update(version=2),
            lambda e: e.update(eligibility=[0, 0]),
            lambda e: e.update(runs=[[2, 1], [1, 2]]),
            lambda e: e.update(runs=[[1, 1], [2, 1]]),
            lambda e: e.update(executions=1),
            lambda e: e.update(event="other"),
        )
        for edit in edits:
            with self.subTest(edit=edit):
                check = copy.deepcopy(self.check)
                edit(check["source_independence"])
                with self.assertRaises(ValueError):
                    check_source_capability(1, self.groups, "b", self.decision, check)
        with self.assertRaises(ValueError):
            check_source_capability(1, self.groups, "b", self.decision, {})
        self.groups["a"] = "other"
        with self.assertRaises(ValueError):
            check_source_capability(1, self.groups, "b", self.decision, self.check)

    def test_receipt_service_meter_and_legacy_denominator(self):
        legacy = check_source_capability(1, self.groups, "b", self.decision, self.check)
        self.assertNotIn("stages", legacy)
        self.assertEqual(_stage_totals([dict(ordinary=legacy)]), {})
        stages = dict(version=1, probe=dict(requests=4, ns=3, identity_hits=0, key_hits=2),
                      construction=dict(requests=4, ns=1), evaluation=dict(requests=2, ns=25),
                      recovery=dict(requests=4, ns=1, declarations=3, eligibility=1))
        evidence = self.check["source_independence"]
        evidence.update(stages=stages, construction_count=4)
        measured = check_source_capability(1, self.groups, "b", self.decision, self.check)
        self.assertEqual(measured["stages"], stages)
        totals = _stage_totals([dict(ordinary=r) for r in (legacy, measured, measured)])["stages"]
        self.assertEqual((totals["measured"], totals["unmeasured"]), (2, 1))
        self.assertEqual(totals["probe"], dict(requests=8, ns=6, identity_hits=0, key_hits=4))
        for edit in (lambda s: s.pop("recovery"), lambda s: s.update(version=True),
                     lambda s: s["probe"].update(identity_hits=1),
                     lambda s: s["probe"].update(key_hits=1),
                     lambda s: s["construction"].update(requests=3),
                     lambda s: s["recovery"].update(declarations=4, eligibility=0),
                     lambda s: s["recovery"].update(ns=True),
                     lambda s: s["evaluation"].update(ns=26), lambda s: s["probe"].update(ns=2)):
            bad = copy.deepcopy(self.check)
            edit(bad["source_independence"]["stages"])
            with self.assertRaises(ValueError):
                check_source_capability(1, self.groups, "b", self.decision, bad)
        # Two canonical declaration sets require at least two cold identities,
        # even when the paid eligibility calls share an existing proof.
        evidence.update(construction_count=2)
        stages["construction"]["requests"] = 2
        stages["probe"].update(identity_hits=2, key_hits=0)
        with self.assertRaises(ValueError):
            check_source_capability(1, self.groups, "b", self.decision, self.check)

    def test_matching_syntax_cannot_authorize_a_multiport_or_unbound_scope(self):
        guard = [["value", 1]]
        proof = dict(path="singleton", literals=guard, expression=dict(ports=[""], guard=guard))
        domain = dict(include_displays=True, exclusions=[])
        scope = dict(family="count", source=domain, language={})
        dispatch = SimpleNamespace(direct_source_scopes={"one"})
        self.assertTrue(direct_singleton_source(dispatch, "one", scope, proof))
        self.assertFalse(direct_singleton_source(dispatch, "many", scope, proof))
        self.assertFalse(direct_singleton_source(None, "one", scope, proof))
        for other in (dict(scope, family="meter"), dict(scope, source=dict(domain, include_displays=False)),
                      dict(scope, source=dict(domain, exclusions=["x"]))):
            self.assertFalse(direct_singleton_source(dispatch, "one", other, proof))
        self.assertFalse(direct_singleton_source(dispatch, "one", scope, dict(proof, path="joint")))

    def test_reset_input_requires_one_exact_historical_pair(self):
        first = dict(event="start", reads=["start", "reset"])
        other = dict(event="next", reads=["start", "next"])
        valid = [first, other]
        self.assertTrue(isolated_first_pair(valid, "reset", "start"))
        self.assertFalse(isolated_first_pair(valid, "reset", "next"))
        for extra in (["start"], ["reset", "start", "prior"], ["reset", "start", "start"]):
            self.assertFalse(isolated_first_pair([dict(first, reads=extra)], "reset", "start"))
        self.assertFalse(isolated_first_pair([*valid, dict(other, reads=["reset", "next"])], "reset", "start"))

    def test_observation_and_authority_are_not_inferred_from_a_reset_or_replay(self):
        stats, candidates, formulas = defaultdict(Counter), defaultdict(Counter), {}
        q = dict(numeric_scope="count", expression=dict(code="0", ports=[], guard=[]))
        origins = dict(training={"reset", "start"}, roles={"reset"}, outer={"start"})
        frozen = copy.deepcopy(origins)
        for observable in (True, True, False):
            record_reset_reader(stats, dict(status="unknown", observable=observable),
                                q, "roles+training", origins, {"reset"}, {"reset": "start"}, candidates, formulas)
        record_reset_reader(stats, dict(status="supported", observable=True),
                            dict(q, qualification_origin={"read_count": 2}), "measurement", None,
                            {"reset"}, {"reset": "start"}, candidates, formulas)
        self.assertEqual(stats["authorization_input"], {"origin_present": 1, "no_qualification_origin": 3})
        self.assertEqual(stats["unknown_verdict_observation"], {"observed": 2, "unreadable": 1})
        self.assertEqual(stats["pair_scope"], {"other_readers": 1})
        self.assertEqual(len(formulas), 1)
        self.assertEqual(sorted(candidates["count"].values()), [1, 2])
        self.assertEqual(origins, frozen)

    def test_omitting_a_pair_must_rederive_the_same_minimal_guard(self):
        def row(ref, value, result, state):
            return dict(event=ref, before=value, after=result, state=dict(features=state, slots={}))

        rows = [row("first", 2, 2, {"value": 2}), row("later", 2, 2, {"value": 2}),
                row("conflict", 1, 3, {"value": 1})]
        proof, = term_proofs(rows, "0", []).values()
        expr = proof["expression"]
        self.assertEqual(reduced_training_proof(rows, expr, proof, {}), "same_guard_proof")
        self.assertEqual(reduced_training_proof(rows[1:], expr, proof, {}), "same_guard_new_witness")
        self.assertEqual(reduced_training_proof(rows[2:], expr, proof, {}), "no_positive")
        self.assertEqual(reduced_training_proof(rows[1:2], expr, proof, {}), "cover_not_derived")
        self.assertEqual(reduced_training_proof(rows[1:], expr, None, {}), "fits_without_original_cover")
        self.assertEqual(reduced_training_proof([], expr, proof, {}), "no_remaining_row")
        self.assertEqual(reduced_training_proof([row("late", 2, 2, {})], expr, proof, {}), "unreadable")
        unconditional = dict(expr, guard=[])
        self.assertEqual(reduced_training_proof(rows[1:], unconditional, None, {}), "counterexample")
        self.assertEqual(reduced_training_proof(rows[1:2], unconditional, None, {}), "same_unconditional_rule")

    def test_only_independent_singletons_lose_incidental_calibration(self):
        guard = [["value", 1]]
        expression = dict(ports=[""], guard=guard)
        self.assertTrue(singleton_guard_columns(expression, guard, {}))
        for new in ([["display/one", 2]], [["future", 0]], [*guard, ["command", 3]]):
            self.assertFalse(singleton_guard_columns(dict(expression, guard=new), new, {}))
        self.assertFalse(singleton_guard_columns(dict(expression, ports=["display/z"]), guard, {}))
        claim = dict(predicate="key", expression=expression, relation_reads=[], reads=["train", "role"])
        images = {digest(expression): {"train", "calibration", "role"}}
        isolated = {digest(expression): {"train", "role"}}
        args = ("train", [dict(predicate="key", reads=["train"])], [claim], set(next(iter(images.values()))), images)
        self.assertEqual(check_count_sources(*args, singletons=isolated), 1)
        with self.assertRaises(ValueError):
            check_count_sources(*args)
        claim["relation_reads"] = [{}]
        with self.assertRaises(ValueError):
            check_count_sources(*args, singletons=isolated)
        claim["reads"].append("calibration")
        self.assertEqual(check_count_sources(*args, singletons=isolated), 0)
