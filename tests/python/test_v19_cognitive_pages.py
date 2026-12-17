"""Integrity, recovery bounds and directory accounting of packed cognitive pages."""
from hashlib import sha256
import json
import unittest
import zlib

from scripts.v19_cognitive_pages import CODEC, decoded_page
from tests.bench.v18_checkpoint_costs import checked_pages


class CognitivePages(unittest.TestCase):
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
