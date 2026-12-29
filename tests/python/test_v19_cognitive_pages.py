"""Integrity, recovery bounds and directory accounting of packed cognitive pages."""
from hashlib import sha256
import json
import unittest
import zlib

from scripts.v19_cognitive_pages import CODEC, decoded_page
from tests.bench.v18_checkpoint_costs import checked_pages


class CognitivePages(unittest.TestCase):
    def test_an_unpaged_input_and_a_checkpoint_page_cannot_be_interchanged(self):
        from scripts.v19_cognitive_pages import decoded_document

        for data in ({"schema_version": 1, "nodes": [["named", [], []]]}, [["named", [], []]]):
            raw = json.dumps(data).encode()
            parts = {"a": zlib.compress(raw)}
            for codec in ("gear-v2", "zlib-gear-v1"):
                manifest = dict(codec=codec, chunks=["a"], bytes=len(raw), sha256=sha256(raw).hexdigest())
                yes, no = ((decoded_document, decoded_page) if isinstance(data, dict)
                           else (decoded_page, decoded_document))
                self.assertEqual(yes(manifest, parts.get), data)
                self.assertRaises(ValueError, no, manifest, parts.get)
                self.assertRaises(ValueError, yes, dict(manifest, sha256="0"*64), parts.get)
        self.assertRaises(ValueError, decoded_document, self.first, self.blocks.get)

    def setUp(self):
        self.blocks = {}
        self.reads = 0
        self.first, self.second = self.pack([[1], [2]], [[3], [4]])
        self.main, self.other = self.pack([self.first["sha256"], [1], [[10]]],
                                          [self.second["sha256"], [2], [[20]]], raw=True)
        self.main["base"] = self.first
        self.other["base"] = self.second

    def pack(self, *entries, raw=False):
        parts = [json.dumps(obj).encode() for obj in entries]
        block = b"".join(parts)
        data = block if raw else zlib.compress(block)
        key = sha256(data).hexdigest()
        self.blocks[key] = data
        return [dict(codec=CODEC, offset=sum(map(len, parts[:i])), bytes=len(part), rows=2,
                     chunks=[key], raw_chunks=[1] if raw else [], sha256=sha256(part).hexdigest())
                for i, part in enumerate(parts)]

    def get(self, key):
        self.reads += 1
        return self.blocks[key]

    def test_decode_once_without_sharing_mutable_rows(self):
        blocks = {}
        a = decoded_page(self.main, self.get, blocks)
        self.assertEqual(a, [[10], [2]])
        a[1].clear()
        self.assertEqual(decoded_page(self.other, self.get, blocks), [[3], [20]])
        self.assertEqual(decoded_page(self.first, self.get, blocks), [[1], [2]])
        self.assertEqual(self.reads, 2)

    def test_crossed_base_truncated_page_and_invalid_slots(self):
        for changed in (dict(base=self.second), dict(base=self.main), dict(offset=True),
                        dict(rows=False), dict(raw_chunks=[True]), dict(offset=1), dict(bytes=1)):
            with self.assertRaises(ValueError):
                decoded_page(dict(self.main, **changed), self.get)
        for indices in ([2, 1], [1, 1], [False], [3], [], [1.0]):
            (entry,) = self.pack([self.first["sha256"], indices, [[2]]*len(indices)])
            with self.assertRaises(ValueError):
                decoded_page(dict(entry, base=self.first), self.get)

    def test_against_parent_and_row_totals(self):
        previous = dict(page_size=1024, nodes=2, pages=[self.first])
        child = dict(previous, pages=[self.main])
        accounting = dict(encoded_rows=1, retained_rows=1, blocks=1, payload_bytes=self.main["bytes"], delta_pages=1)
        changes = dict(changed_pages=[1], reused_pages=0, storage=accounting)
        self.assertEqual(checked_pages(child, changes, previous)["changed_descriptors"], 1)
        for key in accounting:
            with self.assertRaises(ValueError):
                checked_pages(child, dict(changes, storage=dict(accounting, **{key: 0})), previous)
        with self.assertRaises(ValueError):
            checked_pages(child, changes, dict(previous, pages=[self.second]))
        with self.assertRaises(ValueError):
            checked_pages(child, dict(changed_pages=[1], reused_pages=0), previous)

    def test_physical_columns_are_local_to_each_authenticated_payload(self):
        names = ["事件", "键"]
        inline = ["integer_columns_v1", 1, names, [-1, 4]]
        repeat = ["integer_columns_v1", 1, 1, [3, 5]]
        rows = [["dict", 1, [["事件", -1], ["键", 4]]], ["dict", 1, [["事件", 3], ["键", 5]]]]
        main, = self.pack([inline, repeat])
        delta, = self.pack([self.first["sha256"], [1, 2], [inline, repeat]])
        delta["base"] = self.first
        result = decoded_page(main, self.get)
        self.assertEqual(result, rows)
        result[0][2][1][1] = 0
        self.assertEqual(result[1], rows[1])
        self.assertEqual(decoded_page(main, self.get), rows)
        self.assertEqual(decoded_page(delta, self.get), rows)
        work = ["scalar_work_slots_v1", [[3, 7], [7, 3], [3, 7]]]
        queued, = self.pack([work, None], raw=True)
        expected = [["scalar_work", [[["ref", a], ["ref", b]] for a, b in work[1]]], None]
        self.assertEqual(decoded_page(queued, self.get), expected)
        gear = {k: v for k, v in queued.items() if k not in ("offset", "rows")}
        self.assertEqual(decoded_page(dict(gear, codec="gear-v2"), self.get), expected)
        self.assertEqual(decoded_page(queued["chunks"][0], self.get), expected)
        with self.assertRaisesRegex(ValueError, "page changed"):
            decoded_page(dict(main, sha256="0"*64), self.get)

    def test_invalid_column_reference_repetition_and_work_slots(self):
        inline = ["integer_columns_v1", 1, ["key"], [-1]]
        ref = ["integer_columns_v1", 1, 1, [3]]
        for row in (["integer_columns_v1", 1, 2, [3]], ["integer_columns_v1", 2, 1, [3]],
                    ["integer_columns_v1", 1, True, [3]], ["integer_columns_v1", 1, 1, []],
                    ["integer_columns_v1", 1, ["k", "k"], [1, 2]],
                    ["integer_columns_v1", 1, 1, [True]], ["integer_columns_v1", 1, 1, [2**63]],
                    ["scalar_work_slots_v1", [[True, 2]]], ["scalar_work_slots_v1", [[3, 0]]],
                    ["scalar_work_slots_v1", [[3]]], ["scalar_work_slots_v1", [[3, 2**63]]]):
            entry, = self.pack([inline, row])
            with self.assertRaises(ValueError):
                decoded_page(entry, self.get)
        base, = self.pack([inline, ref])
        crossed, = self.pack([base["sha256"], [2], [ref]])
        with self.assertRaisesRegex(ValueError, "name source"):
            decoded_page(dict(crossed, base=base), self.get)
        chain, = self.pack([inline, ref, ["integer_columns_v1", 1, 2, [4]]])
        with self.assertRaisesRegex(ValueError, "name source"):
            decoded_page(dict(chain, rows=3), self.get)
