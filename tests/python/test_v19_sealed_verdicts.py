import hashlib
import unittest

from scripts.v14_public_prefix import VERDICT_INPUTS, expand_effect_verdicts


class VerdictTableTests(unittest.TestCase):
    def test_view_and_all_required_references(self):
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
