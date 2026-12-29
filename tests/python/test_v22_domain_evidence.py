"""A forged agreement, missing member and broken prefix never become a claim."""
from unittest import TestCase

from scripts.v22_domain_reads import domain_reads
from tests.bench.v22_domain_evidence import probe
from tests.python.test_v22_domain_reads import HISTORY, scenario


class Probes(TestCase):
    def test_support_and_original_veto_are_individual_inputs(self):
        prefix, issue = scenario(HISTORY)
        claim = domain_reads(prefix, issue)
        counts = probe(prefix, issue, claim)
        self.assertEqual(counts["withdrawn_source"], 2)
        self.assertEqual(counts["withdrawn_veto"], 2)
        self.assertEqual(counts["omitted_claim"], 1)
        self.assertEqual(counts["unauthorized_control"], 1)
        self.assertEqual(counts["omitted_member"], 1)
        self.assertEqual(counts["typed_veto"], 1)
        self.assertEqual(counts["retired_program"], 1)
        self.assertEqual(counts["forged_agreement"], 1)
        self.assertEqual(counts["insufficient_after_mask"], 2)
        self.assertEqual(counts["old_disagreement_restore"], 1)

    def test_no_masked_proof_entitles_a_new_command(self):
        prefix, issue = scenario(HISTORY[:4])
        counts = probe(prefix, issue, domain_reads(prefix, issue))
        self.assertEqual(counts["forged_agreement"], 1)
        self.assertEqual(counts["withdrawn_source"], 0)
        self.assertEqual(counts["omitted_member"], 1)
        self.assertEqual(counts["withdrawn_veto"], 2)
        self.assertEqual(counts["retired_program"], 0)
