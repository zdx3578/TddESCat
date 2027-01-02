import hashlib
import unittest

from scripts.v14_public_prefix import VERDICT_INPUTS, expand_effect_verdicts


class VerdictTableTests(unittest.TestCase):
    def make_table(self):
        n = 2049
        sha = "3" * 64
        order = hashlib.sha256()
        declarations = []
        for i in range(n):
            row = dict.fromkeys(VERDICT_INPUTS, "frozen")
            row["query_ref"] = hashlib.sha256(str(i).encode()).hexdigest()
            order.update(row["query_ref"].encode())
            declarations.append(row)
        template = dict(actual=[1, 0], raw_value=[1, 0], raw_effect=True, observable=True,
                        observation_reason="observed", applicability="applicable", agreement="supported",
                        status="supported", independent=False, joint_status="established", phase=-1,
                        window="final", event="e")
        view = dict(format="sealed-effect-coverage/v1", count=n, decision_sha256=sha)
        table = dict(format="sealed-effect-verdicts/v1", count=n, decision_sha256=sha, query_sha256=order.hexdigest(),
                     templates=[template, dict(template, independent=True)], slots=[1 + i % 2 for i in range(n)])
        from tests.bench.v14_computation_process import digest
        table["output_sha256"] = digest(dict(templates=table["templates"], slots=table["slots"]))
        check = dict(event_ref="e", coverage=dict(queries=view), effect_query_checks=table)
        return n, sha, declarations, template, table, check

    def test_prior_and_typed_readings_stay_with_their_original_query(self):
        from tests.bench.v14_computation_process import digest

        n, sha, declarations, base, table, check = self.make_table()
        prior = dict(status="refuted", event="last")
        reading = dict(interface="i", operand={"v": 1}, value=[1, 0], model="m", port=1,
                       query=declarations[3]["query_ref"], status="supported")
        templates = [base, dict(base, prior_evidence=None), dict(base, prior_evidence=prior),
                     dict(base, prior_evidence=None, typed_observation=reading)]
        slots = [1, 2, 3, 4] + [3] * (n - 4)

        def recover(rows, version="v2"):
            output = digest(dict(templates=rows, slots=slots))
            packed = dict(table, templates=rows, slots=slots, output_sha256=output,
                          format="sealed-effect-verdicts/" + version)
            return expand_effect_verdicts(dict(check, effect_query_checks=packed), declarations, sha)["effect_query_checks"]

        restored = recover(templates)
        self.assertNotIn("prior_evidence", restored[0])
        self.assertIsNone(restored[1]["prior_evidence"])
        self.assertEqual(restored[2]["prior_evidence"], prior)
        self.assertEqual(restored[3]["typed_observation"], reading)
        restored[2]["prior_evidence"]["status"] = "mutated"
        restored[3]["typed_observation"]["operand"]["v"] = 0
        self.assertEqual(restored[-1]["prior_evidence"]["status"], "refuted")
        self.assertEqual(reading["operand"]["v"], 1)
        with self.assertRaises(ValueError):
            recover(templates, "v1")
        with self.assertRaises(ValueError):
            recover([base] * 4)
        for invalid in (dict(base, extra=None), dict(base, prior_evidence={"status": ""}),
                        dict(base, prior_evidence=dict(prior, event=0)),
                        dict(base, prior_evidence=dict(prior, other=1)),
                        dict(templates[3], typed_observation=dict(reading, query=declarations[0]["query_ref"])),
                        dict(templates[3], typed_observation=dict(reading, status="refuted"))):
            with self.assertRaises(ValueError):
                recover(templates[:3] + [invalid])

    def test_view_and_all_required_references(self):
        n, sha, declarations, template, table, check = self.make_table()
        restored = expand_effect_verdicts(check, iter(declarations), sha)
        rows = restored["effect_query_checks"]
        self.assertEqual(rows, [dict(d, **template) | {"independent": bool(i % 2)}
                                for i, d in enumerate(declarations)])
        rows[0]["actual"][0] = -1
        self.assertEqual(rows[2]["actual"], [1, 0])
        self.assertIs(expand_effect_verdicts(restored, (), None), restored)
        for bad in (dict(table, count=True), dict(table, count=n-1), dict(table, decision_sha256="a" * 64),
                    dict(table, query_sha256="a" * 64), dict(table, slots=[1]*n), dict(table, slots=[2]*n),
                    dict(table, slots=[True]*n), dict(table, extra=0), dict(table, templates=[dict(template, event="x")]),
                    dict(table, templates=[dict(template, definition="x"), template])):
            with self.assertRaises(ValueError):
                expand_effect_verdicts(dict(check, effect_query_checks=bad), declarations, sha)
        with self.assertRaises(ValueError):
            expand_effect_verdicts(check, reversed(declarations), sha)
        with self.assertRaises(ValueError):
            expand_effect_verdicts(check, [declarations[0]]*n, sha)
