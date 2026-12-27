from copy import deepcopy
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v22_publish_extension import derive, proof, reference, trace, verify
from tests.bench.v22_extension_audit import FOLDER, PACKAGE, ROOT, implementation, inputs


class CheckedGainExtension(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blocks = inputs(FOLDER)
        cls.trial = json.loads((FOLDER/"trial.json").read_bytes())
        cls.package = ROOT/PACKAGE/"gap"

    def test_rebuild_from_immutable_series(self):
        self.assertEqual(proof(), (self.package/"extension.proof").read_bytes())
        self.assertEqual(list(map(len, self.blocks.values())), [187, 169, 212])
        earlier = set()
        for group in self.blocks.values():
            games = {x[0] for x in group}
            self.assertTrue(games.isdisjoint(earlier))
            earlier.update(games)

    def test_attached_and_withdrawn_consume_the_same_questions(self):
        for mode, total in (("installed", 327), ("withdrawn", 568)):
            output = json.loads(gzip.decompress((FOLDER/(mode+".json.gz")).read_bytes()))
            receipts = verify(output, self.blocks, mode)
            self.assertEqual(sum(row[2] for row in receipts), total)

    def test_binding_includes_gain_dispatch_and_shared_service(self):
        with TemporaryDirectory() as folder:
            copy = Path(folder)
            original = implementation(ROOT)
            for file in implementation(ROOT, complete=True):
                path = copy/file
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes((ROOT/file).read_bytes())
            serve = copy/PACKAGE/"bin/serve.g"
            source = serve.read_bytes()
            for selector in (b'elif op="gain_select" then', b'ACRead := function', b'ACServe := function'):
                self.assertIn(selector, source)
                serve.write_bytes(source.replace(selector, selector+b' '))
                self.assertNotEqual(implementation(copy), original)
            serve.write_bytes(source.replace(b'elif op="public_domain" then', b'elif op="public_domain" then '))
            self.assertEqual(implementation(copy), original)
            self.assertNotEqual(implementation(copy, complete=True), implementation(ROOT, complete=True))

    def test_parent_basis_is_required(self):
        original = (self.package/"pairs.proof").read_bytes()
        rows = original.splitlines()
        first = list(map(int, rows[0].split()))
        first[-15] += 1
        with self.assertRaises(ValueError):
            derive(b"\n".join([" ".join(map(str, first)).encode(), *rows[1:]]))

    def test_proof_cannot_change_receipt_or_impersonate_activation(self):
        for key in ("files", "source", "parent", "mode"):
            changed = dict(self.trial, **{key: None})
            with self.assertRaises(ValueError):
                verify(changed, self.blocks, "trial")
        first = self.trial["stages"]["derive"]["actions"]["extension"]
        j = next(i for i, x in enumerate(first) if x[1] == 0)
        for i in range(8):
            other = deepcopy(self.trial)
            other["stages"]["derive"]["actions"]["extension"][j][i] += 1
            with self.assertRaisesRegex(ValueError, "different request"):
                verify(other, self.blocks, "trial")

    def test_no_time_credit_for_more_calls_or_less_work_only(self):
        for i in (2, 4):
            other = deepcopy(self.trial)
            for row in other["stages"]["derive"]["timings"]["extension"]:
                if i == 2:
                    row[2] += 10**10
                else:
                    row[2] = row[4] = 10**10
            with self.assertRaisesRegex(ValueError, "unverified extension benefit"):
                verify(other, self.blocks, "trial")
        for j in (19, 20, 21):
            other = deepcopy(self.trial)
            other["stages"]["derive"]["timings"]["extension"][1][j] += 1
            with self.assertRaisesRegex(ValueError, "inconsistent work"):
                verify(other, self.blocks, "trial")
        with self.assertRaises(ValueError):
            verify(dict(self.trial, mode="withdrawn"), self.blocks, "withdrawn")

    def test_an_unpaid_pair_cannot_validate_a_later_conflict(self):
        batch = [("test", i, row) for i, row in enumerate((
            "k 2 2 2 1 1 1 2 1 2 1 2 1 1 a b",
            "k 3 2 2 1 1 2 1 2 1 1 2 1 2 2 1 1 1 a b c",
            "k 4 2 2 1 1 2 2 1 2 1 2 1 2 1 2 2 2 1 1 1 2 a b c d",
        ))]
        self.assertEqual([x[1] for x in trace(batch, True)], [1, 0, 1])
        self.assertEqual([x[1] for x in trace(batch, False)], [1, 1, 1])
        self.assertEqual(reference(batch[-1][2])[-1], [1, 2])
        with self.assertRaises(ValueError):
            reference(batch[-1][2][:-1]+"c")
