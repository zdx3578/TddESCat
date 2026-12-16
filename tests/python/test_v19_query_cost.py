import copy
import unittest

from scripts.v19_query_cost import GroupEvidence, PortExpansion, query_counts, wire
from tests.bench.v14_computation_process import canonical


class QueryCostTests(unittest.TestCase):
    def setUp(self):
        self.action = dict(id=1)
        self.rows = []
        self.check = dict(event_ref="receipt", effect_query_checks=[],
                          coverage=dict(action=self.action, before="before", queries=[]))
        for i, verdict in enumerate(("supported", "refuted")):
            binding = dict(action=self.action, before_ref="before", binding=[4, 5], context="a",
                           definition_version="v", phase=-1, window="final",
                           obligation=dict(definition=str(i), port=1))
            common = dict(query_ref=canonical(binding), definition=str(i), definition_version="v",
                          channel="count-a", context="a")
            details = dict(common, phase=-1, window="final", semantic_digest="digest", qualification=str(i))
            self.rows.append(dict(details, operand=[4, 5], before_ref="before", action=self.action, binding=None,
                                  expression=dict(code=str(i)), predicate="p", semantics="total", holds=True,
                                  value=4, reads=["a", "b"] if i == 0 else ["b", "a"], source_slice=None, port=1))
            self.check["coverage"]["queries"].append(dict(common, role=[4, 5], guard="p",
                semantics="total", expected=4, asserted=True, pre_action_references=self.rows[-1]["reads"],
                verdict=verdict))
            self.check["effect_query_checks"].append(dict(details, event="receipt", status=verdict))

    def test_shared_inputs_keep_conflicting_verdicts_and_separate_obligations(self):
        result = query_counts(iter(self.rows), self.check, "before", self.action, "receipt")
        self.assertEqual(result["families"], {"count": 2})
        self.assertEqual(result["family_statuses"]["count"], {"supported": 1, "refuted": 1})
        self.assertEqual((result["queries"], result["distinct"]["reads"], result["receipt_sets"]), (2, 2, 1))
        self.assertEqual((result["channel_operands"], result["channel_operand_binding_values"]), (1, 1))

    def test_grouping_keeps_mixed_unread_and_cross_group_disagreement(self):
        evidence = GroupEvidence()
        row = self.rows[0]
        for event, group in [("a", "g"), ("b", "g"), ("c", "h"), ("d", "g"), ("e", "g")]:
            evidence.register(event, group)
        for event, status in [("a", "supported"), ("b", "refuted"), ("c", "unknown"),
                              ("d", "supported"), ("e", "inapplicable")]:
            evidence.observe(event, row, status)
        evidence.observe("a", self.rows[1], "supported")
        evidence.observe("c", self.rows[1], "refuted")
        result = evidence.report()
        self.assertEqual(result["claims"], 2)
        self.assertEqual(result["groups_per_claim"], {"2": 2})
        self.assertEqual(result["claim_groups"], 4)
        self.assertEqual(result["claims_with_both_answers"], 2)
        self.assertEqual(result["verdict_sets"],
                         {"supported+refuted+inapplicable": 1, "supported": 1, "refuted": 1, "unknown": 1})
        self.assertEqual(result["query_read_overlap"], {"overlap": 5, "disjoint_recorded_reads": 2})

    def test_cartesian_expansion_distinguishes_missing_and_repeated_cells(self):
        expansion = PortExpansion()
        for predicate, code in [("a", "1"), ("b", "2"), ("b", "2"), ("a", "2")]:
            expression = dict(code=code, ports=["definition-role/a"], guard=[["definition-role/b", 1]])
            q = dict(self.rows[0], predicate=predicate, expression=expression)
            expansion.observe(q, wire(expression), wire(q["operand"]))
        row, = expansion.report()["ports"]
        self.assertEqual((row["guards"], row["expressions"], row["semantics"]), (2, 2, 1))
        self.assertEqual((row["grid"], row["occupied"], row["queries"]), (4, 3, 4))
        self.assertEqual((row["role_inputs"], row["role_guards"]), (2, 2))
        self.assertTrue(row["single_prediction"])
        expansion.observe(dict(q, value=None, phase=2), wire(expression), wire(q["operand"]))
        self.assertEqual(expansion.report()["scoped_ports"], 2)
        self.assertEqual(expansion.report()["single_prediction_queries"], 4)

    def test_unknown_ancestors_and_scope_changes_do_not_inflate_support(self):
        evidence = GroupEvidence()
        self.check["coverage"]["confirmation_group"] = "g"
        query_counts(self.rows, self.check, "before", self.action, "receipt", evidence=evidence)
        for field, other in [("phase", 2), ("definition_version", "v2"), ("operand", [4, 3]),
                             ("action", {"id": 2}), ("context", "other"), ("window", "initial")]:
            evidence.observe("receipt", dict(self.rows[0], **{field: other}), "supported")
        result = evidence.report()
        self.assertEqual(result["groups_per_claim"], {"1": 8})
        self.assertEqual(result["query_read_overlap"], {"unresolved": 8})
        with self.assertRaises(ValueError):
            evidence.register("receipt", "another_group")

    def test_missing_confirmation_group_never_counts_as_a_shared_source(self):
        evidence = GroupEvidence()
        self.check["coverage"]["confirmation_group"] = None
        result = query_counts(self.rows, self.check, "before", self.action, "receipt", evidence=evidence)
        self.assertEqual(result["queries"], 2)
        self.assertEqual(evidence.report()["claims"], 0)
        self.assertEqual(evidence.report()["query_read_overlap"], {"ungrouped": 2})

    def test_missing_extra_duplicate_or_tampered_results_are_rejected(self):
        for mutate in (lambda q, c, u: c.pop(), lambda q, c, u: u.clear(), lambda q, c, u: q.pop(),
                       lambda q, c, u: [a.append(a[0]) for a in (q, c, u)],
                       lambda q, c, u: q[0].update(port=2), lambda q, c, u: u[0].update(asserted=1),
                       lambda q, c, u: c[0].update(status="unknown"),
                       lambda q, c, u: c[1].update(event="other"),
                       lambda q, c, u: q[1].update(before_ref="other")):
            rows, check = copy.deepcopy((self.rows, self.check))
            mutate(rows, check["effect_query_checks"], check["coverage"]["queries"])
            with self.assertRaises(ValueError):
                query_counts(rows, check, "before", self.action, "receipt")
