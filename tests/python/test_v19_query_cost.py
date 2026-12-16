import copy
import unittest

from scripts.v19_query_cost import query_counts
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
