import itertools
import json
from pathlib import Path
import unittest

from tests.bench.autonomous_audit import audit_progress_plan, progress_induction


class ProgressInduction(unittest.TestCase):
    def test_omission_witnesses_and_competing_predictors(self):
        columns = ("remaining_sites", "action", "previous_action")
        cases = [dict(inputs=dict(zip(columns, (x, y, z))), answer=bool(x), event=str((x, y, z)))
                 for x, y, z in itertools.product(range(2), repeat=3) if x == y ^ z]
        groups = [columns[:1], columns[1:]]
        proof = progress_induction(cases, columns, groups)
        self.assertEqual(proof["status"], "covered")
        for rule in proof["explanations"]:
            for row in rule["deletions"]:
                p, n = (cases[row[name+"_occurrence"]-1] for name in ("positive", "negative"))
                self.assertTrue(p["answer"] and not n["answer"])
                self.assertEqual([f for f in rule["fields"] if p["inputs"][f] != n["inputs"][f]], [row["field"]])
        with self.assertRaisesRegex(ValueError, "redundant_progress_column"):
            progress_induction(cases, columns, [columns])
        negative = dict(cases[-1], answer=not cases[-1]["answer"], event="collision")
        conflict = progress_induction([*cases, negative], columns, [])
        self.assertEqual(conflict["status"], "unseparated")
        self.assertTrue(conflict["conflict"]["same_action"])

    def test_projected_roles_and_equalities(self):
        columns = ("remaining_sites", "action", "previous_action")
        cases = [dict(inputs=dict.fromkeys(columns, i), event=str(i), answer=True) for i in range(3)]
        proof = progress_induction(cases, columns, [])
        self.assertEqual(proof["status"], "no_contrast")
        self.assertEqual([row["slot"] for row in proof["template"]["slots"]], [1, 2, 2])
        self.assertEqual([row["arguments"] for row in proof["template"]["instances"]], [[i, i] for i in range(3)])

    def test_native_prefix_omission(self):
        source = Path(__file__).resolve().parents[2]/"docs/changelog/2026-11-26-跨玩法泛化与统一关系闭环/evidence"
        episodes = json.loads((source/"policy-input-audit.json").read_text(encoding="utf-8"))["episodes"]
        cases = [dict(inputs=dict(remaining_sites=row["input"]), event=row["event"], answer=row["kind"] == "advance")
                 for row in itertools.chain.from_iterable(episodes)]
        columns = ("remaining_sites",)
        proof = progress_induction(cases[:-1], columns, [columns])
        witness = proof["explanations"][0]["deletions"][0]
        self.assertEqual(witness["negative"], cases[-2]["event"])
        self.assertIsNone(witness["same_action"])
        self.assertNotIn(cases[-1]["event"], [r["event"] for r in proof["template"]["instances"]])

    def test_current_version_rejects_removed_audit(self):
        with self.assertRaisesRegex(ValueError, "missing_progress_induction"):
            audit_progress_plan({"progress": {}}, {}, set(), {}, executing=False, before=None,
                                action=None, unified_cognition=1)


if __name__ == "__main__":
    unittest.main()
