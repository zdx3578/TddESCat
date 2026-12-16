from copy import deepcopy
from unittest import TestCase

from scripts.v14_public_prefix import (DECLARATION_COLUMN_CODEC, EFFECT_DECLARATIONS_CODEC,
                                       decode_declaration_columns, effect_declarations_storage)


class DeclarationColumns(TestCase):
    def test_order_multiplicity_and_no_shared_mutable_rows(self):
        fields = ["definition", "qualification", "query_ref", "reads"]
        rows = dict(fields=fields, columns=[
            dict(kind="indexed", values=["a", "b"], slots=[1, 2, 1, 2]),
            dict(kind="literal", values=list("ABCD")), dict(kind="literal", values=list("abcd")),
            dict(kind="constant", values=[["ref"]])])
        decoded = decode_declaration_columns(rows, 4)
        self.assertEqual([q["definition"] for q in decoded], list("abab"))
        self.assertEqual([q["query_ref"] for q in decoded], list("abcd"))
        decoded[0]["reads"].append("foreign")
        self.assertEqual(decoded[1]["reads"], ["ref"])
        for slot in (0, True, 3, 1.0, 2):
            changed = deepcopy(rows)
            changed["columns"][0]["slots"][0] = slot
            with self.assertRaises(ValueError):
                decode_declaration_columns(changed, 4)
        for changed in (dict(fields=fields[:-1]), dict(fields=[*fields[:3], "query_ref"]),
                        dict(columns=[dict(rows["columns"][0], slots=[1]*4), *rows["columns"][1:]])):
            with self.assertRaises(ValueError):
                decode_declaration_columns(dict(rows, **changed), 4)

    def test_hybrid_layout_requires_an_explicit_codec(self):
        plain = dict(sha256="a"*64, count=4, bytes=240)
        projected = dict(plain, layout="columns-v1")
        storage = dict(codec=DECLARATION_COLUMN_CODEC, chunks=[projected, plain], count=8)
        self.assertEqual(effect_declarations_storage(dict(effect_declarations_storage=storage)), storage)
        for update in (dict(codec=EFFECT_DECLARATIONS_CODEC), dict(chunks=[plain, plain]),
                       dict(chunks=[dict(projected, layout="unrecognized"), plain])):
            with self.assertRaises(ValueError):
                effect_declarations_storage(dict(effect_declarations_storage=dict(storage, **update)))
