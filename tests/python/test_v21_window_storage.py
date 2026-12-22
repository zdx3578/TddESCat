import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v14_public_validation import diagnostic_chunks, publish_diagnostic
from scripts.v14_public_windows import window_effects, window_verdicts


class LazyDeclarations:
    def __init__(self, fields):
        self.fields = fields

    def get(self, k, default=None):
        if k not in self.fields:
            raise AssertionError(f"Unused evidence materialized at {k}")
        return self.fields.get(k, default)

    def __getitem__(self, k):
        return self.fields[k]


class WindowStorageTests(unittest.TestCase):
    def test_query_occurrences_and_proof_only_readers(self):
        facts = [dict(ref="r", status="refuted"), dict(ref="s", status="supported"), dict(ref="u")]
        fields = dict(before_ref="previous", question_contracts=[dict(question="preserve")],
                      effect_declarations=[dict(query_ref=ref) for ref in ("r", "s", "v", "u", "s")])
        full = window_effects(fields, dict(predicted_values=dict(data=1)), dict(revisions=[2]), facts, summary=False)
        short = window_effects(LazyDeclarations(dict(fields, effect_declarations=[
            LazyDeclarations(row) for row in fields["effect_declarations"]])),
            LazyDeclarations({}), LazyDeclarations({}), facts, summary=True)
        self.assertEqual(full["before"]["forecast"], dict(data=1))
        self.assertEqual(full["revisions"], [2])
        self.assertEqual(short["before"]["uses"], fields["question_contracts"])
        self.assertNotIn("forecast", short["before"])
        self.assertNotIn("revisions", short)
        self.assertEqual([r["query"] for r in short["queries"]], ["r", "s", "v", "u", "s"])

        def outcomes(evidence):
            audit = dict(evidence, residuals=[], sources=[], construction_uses=[], controls=[],
                         arbitration=dict(ranking_verified=True, choice="q"), goal=dict(plan=None, recheck=None),
                         whole_effect=dict(complete=True, unexplained_pixels=0))
            rows = [dict(audit=audit, receipt=dict(public=dict(phases=[])), cognition=dict(verdict="L"))]
            return window_verdicts(rows, [], None)

        self.assertEqual(outcomes(full), outcomes(short))
        self.assertEqual(outcomes(short)["prediction"]["counts"], dict(refuted=1, supported=2, unread=2))
        short["queries"][0]["verification"]["status"] = "supported"
        self.assertNotEqual(outcomes(full), outcomes(short))
        self.assertEqual(facts[0]["status"], "refuted")

    def test_atomic_report_plain_and_gzip(self):
        payload = dict(windows=[dict(start=1, end=5, actions=[dict(作用="同令", values=list(range(30000)))])],
                       termination=None)
        expected = (json.dumps(payload, indent=2, ensure_ascii=False)+"\n").encode()
        with TemporaryDirectory() as folder:
            root = Path(folder)
            output = root/"windows.json"
            archive = root/"windows.json.gz"
            publish_diagnostic(output, diagnostic_chunks(payload))
            publish_diagnostic(archive, diagnostic_chunks(payload))
            self.assertEqual(output.read_bytes(), expected)
            self.assertEqual(gzip.decompress(archive.read_bytes()), expected)

            def interrupted():
                yield b"partial"
                raise OSError("write interrupted")

            with self.assertRaises(OSError):
                publish_diagnostic(output, interrupted())
            self.assertEqual(output.read_bytes(), expected)
            self.assertEqual(set(root.iterdir()), {output, archive})
