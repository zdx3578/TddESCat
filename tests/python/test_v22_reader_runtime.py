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

    def test_contact_competition_audited_before_ranking(self):
        from collections import Counter
        import numpy as np
        from scripts.v22_foundation import contact_effects
        from scripts.v22_goal_producers import independent_roles, joint_solutions

        cases = json.loads((Path(__file__).parents[1]/"fixtures/v22_reader_contact.json").read_bytes())
        menu = [1, 2, 5, 6, 7]
        for data, status in zip(cases, ("change", "hold", "unknown", "split"), strict=True):
            report = data["report"]
            joint = report["joint"]
            with self.subTest(status=status):
                paid = audit_domain(**deepcopy(data), before="u", menu=menu)
                self.assertEqual(len(paid), int(status != "hold"))
                contact, = joint["contacts"]
                self.assertEqual(contact["status"], status)
                for name, value in (("witness", [0, 1]), ("status", "bad"), ("color", -1), ("slot", True)):
                    changed = deepcopy(data)
                    changed["report"]["joint"]["contacts"][0][name] = value
                    with self.assertRaisesRegex(ValueError, "contact"):
                        audit_domain(**changed, before="u", menu=menu)
                before = np.asarray(data["frame"])
                history = [dict(row, prior=np.asarray(row["prior"]), after=np.asarray(row["after"]))
                           for row in data["history"]]
                holds = set()
                targets, writers = independent_roles(history, before, menu, report.get("member_version", 1), 0,
                                                     holds=holds)
                self.assertIn((6, 4, 2), set().union(*writers.values()))
                actual = joint_solutions(targets, writers, holds=holds)
                self.assertEqual((6, 4, 2) in set().union(*actual.values()), status != "hold")
                counts = Counter()
                result = contact_effects(report, [6, 0, 0], before, before, counts, {})
                self.assertEqual((result["compared"], counts["contact_tested"]), (0, 0))
                self.assertEqual(counts["contact_answers"], int(status in ("hold", "change")))
                for changes in (False, True):
                    after = before.copy()
                    if changes:
                        after[2, 3] = 0
                    counts = Counter()
                    result = contact_effects(report, [6, 4, 2], before, after, counts, {})
                    valid = status in ("hold", "change")
                    self.assertEqual(counts["contact_tested"], int(valid))
                    self.assertEqual(counts["contact_correct"], int(valid and (changes == (status == "change"))))
                    self.assertEqual(result["first"] is not None, valid and (changes != (status == "change")))

    def test_legacy_joint_domain_has_no_contact_score(self):
        data = json.loads((Path(__file__).parents[1]/"fixtures/v22_reader_runtime.json").read_bytes())
        report = data["report"]
        report["counts"].pop("contact_uses")
        report["joint"].pop("contacts")
        report["joint"]["version"] = 1
        self.assertEqual(len(audit_domain(**data, before="u", menu=[1, 2, 5, 6, 7])), 1)

    def test_conflict_does_not_suppress_unobserved_contact(self):
        from collections import Counter
        import numpy as np
        from scripts.v22_foundation import contact_effects
        from scripts.v22_operational import checked_contacts
        case = json.loads((Path(__file__).parents[1]/"fixtures/v22_reader_contact.json").read_bytes())[-1]
        report = case["report"]
        program = report["programs"][0]
        joint = report["joint"]
        incoming = np.array(case["frame"])
        incoming[2, 4] = 6
        entry = joint["contacts"][0]
        entry.update(color=6, status="split_unknown")
        examples = [(dict(r, prior=np.array(r["prior"]), after=np.array(r["after"])), origin)
                    for r, (_, origin) in zip(case["history"], program["atoms"], strict=True)]
        proofs = [(program["pattern"], [], examples)]
        rows = [(report["offers"][0], {})]
        self.assertEqual(checked_contacts(rows, joint, proofs, [], incoming), set())
        seen = contact_effects(report, [6, 4, 2], incoming, incoming, Counter(), {})
        self.assertEqual(seen["pending"], {"split_unknown": 1})
        entry["status"] = "split"
        with self.assertRaisesRegex(ValueError, "counterexample"):
            checked_contacts(rows, joint, proofs, [], incoming)
