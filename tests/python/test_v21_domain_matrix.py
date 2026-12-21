import unittest
from copy import deepcopy

from tests.bench.v21_domain_matrix import attribution, matrix, paired


class DomainAudit(unittest.TestCase):
    def setUp(self):
        self.frozen = dict(command=[6, 5, 7], version=42, before="b", scope=["a"], status="forecast",
                           parts=[dict(kind="clock", writes=[[1, 2, 3, 4]])])
        self.disabled = dict(self.frozen, scope=[], status="unseen")
        self.paid = dict(status="supported", event="e", changed=1)
        self.deferred = dict(self.paid, status="abstained")

    def test_eligibility_is_the_only_edit(self):
        row = paired(self.disabled, self.frozen, self.deferred, self.paid)
        self.assertEqual((row["without"], row["enabled"]), ("abstained", "supported"))
        self.assertEqual(row["writes"], [[[1, 2, 3, 4]]])
        for patch in (dict(before="another"), dict(command=[6, 7, 5]), dict(parts=[]), dict(version=43)):
            with self.assertRaisesRegex(ValueError, "edits"):
                paired(dict(self.disabled, **patch), self.frozen, self.deferred, self.paid)
        with self.assertRaisesRegex(ValueError, "Incompatible"):
            paired(self.disabled, self.frozen, dict(self.paid, status="refuted"), self.paid)
        with self.assertRaisesRegex(ValueError, "unchanged"):
            paired(self.frozen, self.frozen, self.deferred, self.paid)

    def test_account_unexplained_and_isolated_opportunities(self):
        row = paired(self.disabled, self.disabled, self.deferred, self.deferred)
        rows = [dict(row, step=1, opportunity="no_explanation"), dict(separate="isolated", step=2)]
        table = matrix([dict(events=rows), dict(events=deepcopy(rows))])
        self.assertEqual(table["cells"]["abstained"]["abstained"], [[0, 1], [1, 1]])
        self.assertEqual(table["opportunities"], {"no_explanation": 2})
        self.assertEqual(table["separate"], {"isolated": [[0, 2], [1, 2]]})

    def test_revised_can_lose_and_need_no_nonempty_key(self):
        score = dict(reference=dict(numerator=1, denominator=7), selected=dict(numerator=1, denominator=6))
        prediction = dict(projection=dict(call=dict(mode="modified")),
                          regulation=dict(reason="revised", readings=[dict(key=[])]), regulation_result=score)
        outcome = attribution(prediction, {})
        self.assertTrue(outcome["modified"] and outcome["revised"] and outcome["worse"])
        self.assertFalse(outcome["improved"] or outcome["nonempty"] or outcome["experiment"])
