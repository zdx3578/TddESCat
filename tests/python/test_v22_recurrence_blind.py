from copy import deepcopy
from unittest import TestCase

from scripts.v22_blind_reads import Measurements
from scripts.v22_object_recurrence import bind, observe
from scripts.v22_operational import digest
from scripts.v22_recurrence_blind import Effects, compare_words, verify_source, verify_terminal
from tests.python.test_v22_object_recurrence import setup, wave


def role_trial(split=False):
    old, p, issue = setup(split)
    for row in issue["rows"]:
        row["id"] = digest([row["sites"], 0, 1, row["value"]])
    claim = bind(p, old, issue, {})
    answer = observe(claim, wave(3, [1, 1, 4, 0], [2, 2, 4, 0], [3, 4, 4, 0]))
    groups = {r["id"]: dict(n=len(r["sites"]), paid=dict(correct=1, wrong=int(not split)), cuts=[])
              for r in issue["rows"]}
    return claim, answer, groups


class BlindMembership(TestCase):
    def test_single_member_omission_and_actual_alternative_roles(self):
        for split in (True, False):
            claim, answer, groups = role_trial(split)
            verify_terminal(claim, answer, groups)
            self.assertRaises(ValueError, verify_terminal, claim, answer, {})
            self.assertRaises(ValueError, verify_terminal, claim, dict(answer, actual=[3, 3]), groups)
            self.assertRaises(ValueError, verify_terminal, claim, dict(answer, omit=1), groups)
            altered = deepcopy(claim)
            altered["roles"][0] = None
            self.assertRaises(ValueError, verify_terminal, altered, answer, groups)

    def test_an_equal_endpoint_alone_cannot_witness_an_intermediate_claim(self):
        self.assertEqual(compare_words([[1, 1, 2], [2, 2, 3]], [[1, 1, 4], [2, 4, 3]]), [1, 2, 4])
        self.assertIsNone(compare_words([[1, 1, 3]], [[1, 1, 3], [2, 3, 2], [3, 2, 3]]))
        self.assertRaises(ValueError, compare_words, [[1, 1, 2]], [[1, 1, 3]])

    def test_changed_context_does_not_earn_causal_feedback(self):
        ledger = Measurements()
        effect = Effects("case")
        claim, answer, groups = role_trial(True)
        effect.terminal(dict(step=3, event="e3"), claim, answer, groups, [])
        effect.attach(ledger)
        self.assertEqual(ledger.dimensions["发生身份"]["status"], "equivalent")
        self.assertFalse(ledger.feedback)
        self.assertNotIn("干预与因果", ledger.dimensions)

    def test_receipt_membership_and_temporal_direction_are_mandatory(self):
        old, p, issue = setup()
        row = dict(step=1, event="e1", before="e0", action=issue["command"],
                   generated_reads=dict(seal="old"))
        verify_source(old, row, phase=False)
        for key, value in (("word", [[1, 1, 2], [1, 2, 3]]), ("sites", [1, 1]), ("event", "e2")):
            fake = dict(old, **{key: value})
            fake["id"] = digest({k: v for k, v in fake.items() if k != "id"})
            self.assertRaises(ValueError, verify_source, fake, row, phase=False)
        self.assertRaises(ValueError, verify_source, old, dict(row, action=p.with_command([1, -1, -1]).command),
                          phase=False)

    def test_distinct_alias_is_not_an_indispensable_external_test(self):
        claim, answer, groups = role_trial()
        alias = dict(test=[0, 4, 0], status="alias", observed=1, loss="output")
        groups[claim["roles"][0]]["cuts"] = [dict(alias, key=1)]
        claim["external"] = [dict(alias, role=claim["roles"][0], opposing="e2")]
        verify_terminal(claim, answer, groups)
        claim["external"][0]["status"] = "required"
        self.assertRaises(ValueError, verify_terminal, claim, answer, groups)
