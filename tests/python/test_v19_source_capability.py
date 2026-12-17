import copy
from types import SimpleNamespace
import unittest

from scripts.v14_effect_alternatives import ConfirmationGroups
from scripts.v18_numeric_cover import direct_singleton_source, singleton_guard_columns
from scripts.v18_numeric_dispatch import check_count_sources
from scripts.v19_source_capability import check_source_capability, _STEPS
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
