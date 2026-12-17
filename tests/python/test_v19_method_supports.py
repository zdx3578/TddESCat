import unittest
from scripts.v14_public_validation import output_observation_proofs
from tests.bench.v14_numeric_process import construction_derivations, digest


class ConstructionSupports(unittest.TestCase):
    def test_published_branches_are_isolated(self):
        primary = dict(id="m", body=dict(kind="Call"), reads=["a"], questions=["q0"], sources=["left", "right"])
        alternative = dict(reads=["b"], questions=["q1"], sources=["later-left", "later-right"])
        method = dict(primary, support_paths=[alternative])
        first, next_method = construction_derivations(method)
        self.assertEqual(first, primary)
        self.assertEqual(next_method, dict(primary, **alternative))
        lookup = output_observation_proofs(None, evidence=[], methods=[method])
        term = dict(kind="ApplyMethod", method="m", operators=[])
        source = dict(root=1, term=term)
        selected = dict(source, supports={"m": digest(["m", alternative["sources"]])})
        self.assertEqual(lookup.method_reads(dict(method_applications=[source])), {"a"})
        self.assertEqual(lookup.method_reads(dict(method_applications=[selected])), {"b"})
        with self.assertRaisesRegex(ValueError, "Unpublished"):
            lookup.method_reads(dict(method_applications=[dict(source, supports={"m": "absent"})]))

    def test_no_program_override_or_empty_proofs(self):
        for paths in ([], None, [{}], [{"body": "changed"}]):
            with self.assertRaises(ValueError):
                list(construction_derivations(dict(id="m", support_paths=paths)))
