"""Challenge both a signed claim and the reviewer's own high-level reconstruction."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from scripts.v22_generated_reads import GeneratedReadAudit, Prefix
from scripts.v22_operational import digest
from scripts.v22_reader_semantics import ReaderSemantics, adjacent, challenge, gates
from tests.python.test_v22_generated_reads import first_public


def stream():
    frames = [[1, 1, 7], [2, 2, 7], [1, 1, 7], [2, 2, 7], [1, 1, 7]]
    samples = [adjacent(f"e{i+1}", f"e{i}", [i % 2+1, -1, -1], np.array([frames[i]], dtype=np.uint8),
                        [[frames[i+1]]]) for i in range(4)]
    p = Prefix(samples, np.array([frames[-1]], dtype=np.uint8), [1, -1, -1])
    sites, values = next(p.groups())
    return p, sites, values


class RawReaderProof(TestCase):
    def test_hidden_phase_and_shared_omission_survive_a_compromised_high_level_check(self):
        source = first_public()
        checker = ReaderSemantics()
        with patch("scripts.v22_generated_reads.original", side_effect=AssertionError), \
                patch("scripts.v22_generated_reads.resulting", side_effect=AssertionError):
            proof = checker.check(**source)
        self.assertEqual(proof["counts"]["phase_slots"], 12)
        self.assertEqual(proof["counts"]["changes"], 4)
        self.assertEqual(proof["counts"]["net"], 2)
        self.assertEqual(proof["counts"]["returned"], 1)
        self.assertEqual(proof["counts"]["unprojected"], 1)
        self.assertEqual(proof["counts"]["member_groups"], 1)
        self.assertRaises(ValueError, checker.check, **source)
        for key in ("omissions", "candidates"):
            bad = deepcopy(source)
            bad["check"]["generated_reads"][key] = []
            self.assertRaises(ValueError, ReaderSemantics().check, **bad)
        for key, value in (("identity", True), ("control", True), ("members", [[1, 0]])):
            bad = deepcopy(source)
            bad["check"]["generated_reads"]["candidates"][0][key] = value
            self.assertRaises(ValueError, ReaderSemantics().check, **bad)

    def test_receipted_eligible_domain_requires_exact_support_and_real_guard(self):
        prefix, sites, values = stream()
        row = dict(status="known", prior=1, value=2, sites=sites, support=[1, 3], path=[[0, 0, 4225]])
        self.assertEqual(gates(prefix, row, values), [0, 2])
        for key, replacement in (("support", [3]), ("support", [1, 3, 1]), ("value", 9), ("prior", 2),
                                 ("path", [[0, 3, 7]]), ("path", [[0, -1, 9]]), ("path", [[1, 0, 4225]])):
            self.assertRaises(ValueError, gates, prefix, dict(row, **{key: replacement}), values)

    def test_actual_aliases_rebind_until_last_role_disappears(self):
        prefix, sites, values = stream()
        retired = set()
        for iteration in range(3):
            q, repairs, withdrawn = prefix.rebound_query(values, sites, retired)
            row = dict(sites=sites, status=q[0], prior=1, value=2, support=[i+1 for i in q[2]],
                       path=q[1], causes=[r["id"] for r in repairs], withdrawn=withdrawn)
            proof = challenge(prefix, row, values, retired)
            self.assertEqual(proof["removed"], row["causes"][0])
            self.assertEqual(proof["effect"], "retained" if iteration < 2 else "lost")
            self.assertEqual(proof["recovered"], row["causes"])
            self.assertRaises(ValueError, challenge, prefix, dict(row, withdrawn=["x"]), values, retired)
            retired.add(proof["removed"])
        self.assertEqual(prefix.rebound_query(values, sites, retired)[0][0], "withdrawn")

    def test_default_and_explicit_semantic_contract(self):
        default = GeneratedReadAudit()
        self.assertNotIn("semantics", default.verify(**first_public()))
        review = GeneratedReadAudit()
        review.semantics = ReaderSemantics()
        packet = first_public()
        extra = review.verify(**packet)["semantics"]
        self.assertEqual(extra["seal"], packet["decision"]["generated_reads"]["seal"])
        self.assertEqual(extra["event"], "e1")
        self.assertEqual(len(review.semantics.samples), 1)
        review.reset()
        self.assertFalse(review.semantics.samples)
        bad = first_public()
        issue = bad["decision"]["generated_reads"]
        issue["reads"] = ["future"]
        del issue["seal"]
        issue["seal"] = digest(issue)
        bad["check"]["generated_reads"]["source"] = issue["seal"]
        self.assertRaises(ValueError, ReaderSemantics().check, **bad)

    def test_reduced_proof_must_preserve_the_original_antecedent(self):
        from scripts.v22_reader_semantics import reduced
        prefix, sites, values = stream()
        cond = dict(status="complete", guards=[[0, 0, 4225]], aliases=[[[0, 0, 4225], [0, 1, 1]]],
                    keys=[[1]], witnesses=[[[1, 2]]])
        row = dict(conditions=cond, sites=sites, value=2)
        checked = reduced(prefix, row, values, [0, 2])
        self.assertEqual(checked["required_terms"], 1)
        self.assertEqual(checked["opponents"], 2)
        for wrong in (dict(keys=[[]], witnesses=[[]]), dict(witnesses=[[[1, 1]]]),
                      dict(guards=[[0, 0, 8450]]), dict(keys=[]), dict(guards=[[0, 3, 7]])):
            self.assertRaises(ValueError, reduced, prefix, dict(row, conditions=dict(cond, **wrong)), values, [0, 2])

    def test_a_whole_obligation_cannot_be_suppressed_even_with_a_new_seal(self):
        from tests.python.test_v22_projection_receipts import fixture
        p, issued = fixture()
        auditor = ReaderSemantics()
        auditor.append(adjacent("e1", "e0", p.command, p.current.reshape(1, 2),
                                [[[2, 2]], [[3, 3]], [[1, 1]]]))
        def issue(ticket):
            ticket = {k: v for k, v in ticket.items() if k != "seal"}
            ticket["seal"] = digest(ticket)
            return auditor.issue(p.current.reshape(1, 2), p.command, issued["before"], ticket, set())
        self.assertEqual(issue(issued)["counts"]["phase_roles"], 2)
        self.assertRaises(ValueError, issue, dict(issued, phases=[]))
        self.assertRaises(ValueError, issue, dict(issued, phases=[issued["phases"][0]]))
        bad = deepcopy(issued)
        bad["phases"][1]["members"] = [[1, 0]]
        self.assertRaises(ValueError, issue, bad)
        self.assertEqual(auditor.restrict(dict(events=[])), 1)
        self.assertFalse(auditor.samples)
        self.assertRaises(ValueError, issue, issued)
