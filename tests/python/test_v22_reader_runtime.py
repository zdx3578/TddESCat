"""Check the complete admission ticket against public inputs, without executing GAP."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from scripts.v22_operational import audit_domain, digest
from scripts.v22_reader_check import generated_word, reader_policy


class LivePolicy(unittest.TestCase):
    def test_counterexample_reopens_the_language(self):
        pattern = [(0, 0, 5), (0, 1, 5)]
        points = [(1, 0), (-1, 0)]
        outputs = [(3, 3), (5, 5)]
        policy = reader_policy(pattern, points, outputs)
        self.assertEqual(policy["definitions"], 29)
        self.assertNotEqual(*(generated_word(policy, pattern, p) for p in points))
        self.assertEqual(reader_policy(pattern, points, outputs[:1]*2)["definitions"], 2)
        self.assertIsNone(reader_policy(pattern, points + points[:1], outputs + outputs[1:]))

    def test_generated_reading_still_requires_the_joint_preimage(self):
        sample = json.loads((Path(__file__).parents[1]/"fixtures/v22_reader_runtime.json").read_bytes())
        report = sample["report"]
        self.assertEqual(report["translation_review"], 1)
        for value in (0, 2, True, None):
            changed = deepcopy(sample)
            changed["report"]["translation_review"] = value
            with self.assertRaisesRegex(ValueError, "translated scope"):
                audit_domain(**changed, before="u", menu=[1, 2, 5, 6, 7])
        proof, = report["joint"]["proofs"]
        self.assertEqual(proof, dict(anchor=1, selected=[1], unknown=[], core=[]))
        self.assertEqual([report["counts"]["joint_"+k] for k in
                          ("commands", "members", "columns", "uses", "computations")], [2, 2, 1, 1, 1])
        for key, value in (("selected", [2]), ("unknown", [2]), ("anchor", 2)):
            changed = deepcopy(sample)
            changed["report"]["joint"]["proofs"][0][key] = value
            with self.assertRaisesRegex(ValueError, "joint"):
                audit_domain(**changed, before="u", menu=[1, 2, 5, 6, 7])

    def test_no_lost_or_replaced_reader(self):
        sample = json.loads((Path(__file__).parents[1]/"fixtures/v22_reader_runtime.json").read_bytes())
        proof = audit_domain(**sample, before="u", menu=[1, 2, 5, 6, 7])
        self.assertEqual(len(proof), 1)
        self.assertEqual(sample["report"]["programs"][0]["axis_agreement"], 1)
        supplier = next(iter(proof.values()))
        self.assertEqual(supplier["events"], ["e1", "e2"])
        self.assertEqual(supplier["negative"], [(1, (6, 2, 2))])
        for edit in ("lose_alias", "order", "replace", "partition", "agreement", "remove"):
            changed = deepcopy(sample)
            p, = changed["report"]["programs"]
            reader = p["reader"]
            policies = reader["policies"]
            if edit == "lose_alias":
                policies.pop()
            elif edit == "order":
                policies.reverse()
            elif edit == "replace":
                policies[0]["code"][-1][0] = 18
            elif edit == "agreement":
                reader["agreement"] = 2
            elif edit == "partition":
                reader["partitions"] += 1
            else:
                del p["reader"]
            # Recompute the outer seal so a rejection must come from the
            # program itself, not an unchanged version field.
            program = {k: p[k] for k in ("pattern", "origins", "axes", "alternatives", "axis_agreement", "reader") if k in p}
            p["version"] = digest(dict(program=program, atoms=p["atoms"]))
            with self.assertRaisesRegex(ValueError, "unverified reader frontier"):
                audit_domain(**changed, before="u", menu=[1, 2, 5, 6, 7])
