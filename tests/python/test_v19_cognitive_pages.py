"""Integrity, recovery bounds and directory accounting of packed cognitive pages."""
from hashlib import sha256
import json
import unittest
import zlib

from scripts.v19_cognitive_pages import CODEC, decoded_page
from tests.bench.v18_checkpoint_costs import checked_pages


class CognitivePages(unittest.TestCase):
    def test_construction_cursor_owner_binds_every_row_and_chunk(self):
        from scripts.v19_cognitive_pages import decoded_construction_release

        rows = [dict(id="α", execution=dict(program="P", source="S", position=42)),
                dict(id="β", execution=None)]
        packed = json.dumps(rows, ensure_ascii=False).encode()
        chunks = {"a": zlib.compress(packed[:9]), "b": packed[9:]}
        owner = dict(codec="gear-v2", chunks=list(chunks), bytes=len(packed), raw_chunks=[2],
                     sha256=sha256(packed).hexdigest())
        marker = dict(format="construction-cursors/v1", count=2, source=owner)
        def release(cursors):
            return dict(library={}, generation=9, target_generation=11, target_withdrawals=["withdrawn"],
                        pending=dict(open_construction=dict(cursors=cursors, role_problems=["q"])))

        def decode(value):
            return decoded_construction_release(release(value), chunks.__getitem__)

        self.assertEqual(decode(rows), release(rows))
        self.assertEqual(decode(marker), release(rows))
        self.assertEqual(marker["source"], owner)
        self.assertEqual(decode([dict(id="legacy")]), release([dict(id="legacy")]))
        for invalid in (None, 3, {}, dict(marker, format="construction-cursors/v2"),
                        dict(marker, count=True), dict(marker, count=1), dict(marker, extra=False)):
            with self.assertRaises(ValueError):
                decode(invalid)
        for changed in (dict(codec=CODEC), dict(bytes=True), dict(bytes=len(packed)-1),
                        dict(sha256="0"*64), dict(raw_chunks=[True]), dict(raw_chunks=[]),
                        dict(raw_chunks=[2, 2]), dict(chunks=["b"]), dict(base=owner)):
            with self.assertRaises(ValueError):
                decode(dict(marker, source=dict(owner, **changed)))
        chunks["a"] += b"extra"
        with self.assertRaises(ValueError):
            decode(marker)
        for bad in ([dict(id="q")], [dict(execution=None)], {}, "abc"):
            chunks["b"] = raw = json.dumps(bad).encode()
            forged = dict(owner, bytes=len(raw), chunks=["b"], raw_chunks=[1], sha256=sha256(raw).hexdigest())
            with self.assertRaises(ValueError):
                decode(dict(marker, count=1, source=forged))

    def test_construction_cursor_ancestry_reopens_older_owners(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.v14_public_prefix import committed_action_verdicts

        with TemporaryDirectory() as root:
            public = Path(root)
            blobs = public / "blobs"
            blobs.mkdir()
            def store(raw):
                digest = sha256(raw).hexdigest()
                (blobs / digest).write_bytes(raw)
                return digest
            rows = [dict(id="older", execution=None)]
            payload = json.dumps(rows).encode()
            part = store(zlib.compress(payload))
            owner = dict(codec="zlib-gear-v1", chunks=[part], bytes=len(payload), sha256=sha256(payload).hexdigest())
            marker = dict(format="construction-cursors/v1", count=1, source=owner)
            def epoch(event, parent, cursors):
                release = dict(pending=dict(open_construction=dict(cursors=cursors)))
                return store(json.dumps(dict(event=event, parent=parent, knowledge_release=release, sequence=1,
                                             cognitive_progress=dict(confirmed=event, counts={}, open=[]),
                                             changes=dict(phase="settled"))).encode())
            older = epoch("older", None, marker)
            head = epoch("latest", older, [])
            observations = dict(watermarks={}, audit_head=None, manifest_order={})
            self.assertEqual(committed_action_verdicts(public, head, observations=observations), {})
            observed = observations["watermarks"]["older"]["knowledge"]
            self.assertEqual(observed["pending"]["open_construction"]["cursors"], rows)
            (blobs / part).write_bytes(b"broken")
            with self.assertRaisesRegex(ValueError, "blob changed"):
                committed_action_verdicts(public, head)

    def test_indexed_pages_restore_every_grammar_and_retain_only_requested_rows(self):
        first, second = ["ref", 3], ["ref", 77]
        rows = [["scalar_work", [[first, second], [second, first]]],
                ["scalar_claims", [first, second]],
                ["dict", 3, [["ascii/key+17", first], ["", second]]],
                ["dict", 7, [["键\"\\\n", first]]], None,
                ["integer_columns_v1", 1, ["键"], [4]],
                ["integer_columns_v1", 1, 6, [3]],
                ["scalar_work_slots_v1", [[3, 77]]],
                ["named", ["record"], [["x", "值"]]]]
        for encoding, options in (("utf-8", dict(separators=(",", ":"))),
                                  ("utf-8-sig", dict(indent=1)), ("utf-16", {})):
            raw = (" \n"+json.dumps(rows, ensure_ascii=False, **options)+" \r").encode(encoding)
            page = dict(codec=CODEC, bytes=len(raw), rows=len(rows), offset=0, chunks=["raw"],
                        raw_chunks=[1], sha256=sha256(raw).hexdigest())
            decoded = decoded_page(page, {"raw": raw}.__getitem__)
            sparse = decoded_page(page, {"raw": raw}.__getitem__, indexed=True)
            self.assertEqual(len(sparse), len(decoded))
            self.assertIsNone(sparse.values[0])
            self.assertEqual(sparse.values[6], decoded[6])
            self.assertEqual(sparse[1], decoded[1])
            self.assertIs(sparse[1], sparse[1])
            self.assertIsNone(sparse.values[0])
            self.assertEqual(list(sparse), decoded)

    def test_indexed_work_slots_validate_before_read_and_expand_only_on_demand(self):
        def page_of(pairs):
            rows = [["ok"], ["scalar_work_slots_v1", pairs]]
            raw = json.dumps(rows, separators=(",", ":")).encode()
            item = dict(codec=CODEC, bytes=len(raw), rows=2, offset=0, chunks=["x"],
                        raw_chunks=[1], sha256=sha256(raw).hexdigest())
            return item, {"x": raw}.__getitem__

        item, read = page_of([[1, 17], [17, 1], [1, 17]])
        page = decoded_page(item, read, indexed=True)
        self.assertEqual(page[0], ["ok"])
        self.assertIsNone(page.values[1])
        self.assertEqual(page[1], decoded_page(item, read)[1])
        self.assertIs(page[1], page[1])
        self.assertIsNot(page[1][1][0], page[1][1][2])
        self.assertIsNot(page[1][1][0][0], page[1][1][2][0])
        for pairs in ([], [[1, 2**63-1]], [[10**18, 1]]):
            item, read = page_of(pairs)
            self.assertEqual(list(decoded_page(item, read, indexed=True)), decoded_page(item, read))
        for value in (False, True, 0, -2, 1.0, "1", None, 2**63, 10**20):
            for pair in ([value, 1], [1, value]):
                item, read = page_of([[1, 2], pair])
                for mode in (False, True):
                    with self.subTest(pair=pair, indexed=mode), self.assertRaises(ValueError):
                        decoded_page(item, read, indexed=mode)

    def test_indexed_replacements_cannot_resurrect_a_row_or_poison_the_shared_block(self):
        from scripts.v18_numeric_dispatch import DispatchGraph

        replacement, = self.pack([self.first["sha256"], [2], [None]], raw=True)
        replacement["base"] = self.first
        graph = dict(root=["ref", 1], nodes=2, page_size=1024, types="types", pages=[replacement])
        self.blocks["types"] = b"[]"
        reader = DispatchGraph(graph, self.get, indexed=True)
        self.assertEqual(reader.node(reader.root), [1])
        self.assertRaises(ValueError, reader.node, ["ref", 2])
        self.assertEqual(reader.decodes, 1)
        self.assertEqual(list(decoded_page(self.first, self.get, reader.blocks, indexed=True)), [[1], [2]])
        self.assertRaises(ValueError, decoded_page, dict(replacement, base=self.second), self.get, indexed=True)
        self.assertRaises(ValueError, decoded_page, dict(self.first, rows=1), self.get, indexed=True)
        self.assertRaises(ValueError, decoded_page, dict(self.first, sha256="0"*64), self.get, indexed=True)

    def test_indexed_legacy_multichunk_pages_check_every_chunk_before_reading(self):
        a, b = b'[["scalar_claims",[["ref",1],', b'["ref",2]]],["tuple",[1]]]'
        store = {"a": zlib.compress(a), "b": zlib.compress(b)}
        entry = dict(codec="zlib-gear-v1", chunks=["a", "b"], bytes=len(a+b), sha256=sha256(a+b).hexdigest())
        self.assertEqual(list(decoded_page(entry, store.get, indexed=True)), json.loads(a+b))
        self.assertRaises(ValueError, decoded_page, dict(entry, sha256="d"*64), store.get, indexed=True)
        store["b"] = b
        mixed = dict(entry, codec="gear-v2", raw_chunks=[2])
        self.assertEqual(list(decoded_page(mixed, store.get, indexed=True)), json.loads(a+b))
        store["a"] += zlib.compress(b"[]")
        self.assertRaises(ValueError, decoded_page, mixed, store.get, indexed=True)

    def test_indexed_invalid_unused_columns_and_malformed_json_are_rejected(self):
        for invalid in (b"{}", b'[["ok"],]', b'[["ok"],broken]', b'[["ok"],null]x',
                        b'[["ok"],["scalar_work",[[["ref",2],["ref",02]]]]]',
                        b'[["ok"],["dict",1,[["k\x00",["ref",1]]]]]',
                        b'[["ok"],["scalar_claims",[["ref", 2],["ref",]]]]',
                        b'[["ok"],["integer_columns_v1",1,2,[5]]]',
                        b'[["ok"],["scalar_work_slots_v1",[[false,1]]]]'):
            page = dict(codec=CODEC, bytes=len(invalid), rows=2, offset=0, chunks=["bad"],
                        raw_chunks=[1], sha256=sha256(invalid).hexdigest())
            for indexed in (False, True):
                with self.subTest(raw=invalid, indexed=indexed), self.assertRaises(ValueError):
                    decoded_page(page, {"bad": invalid}.__getitem__, indexed=indexed)

    def test_indexed_compact_grammar_matches_full_decoder_on_single_byte_mutations(self):
        from scripts.v19_cognitive_pages import _PACKED

        refs = [["ref", 1]]
        block = ["scalar_claims", refs, refs, refs, [[1, 1, 1], [2, 3, 4]]]
        rows = [["scalar_claims", [["ref", 22], ["ref", 14]]],
                [*block, [*refs, *refs]],
                [*block, [1, *refs], refs],
                ["scalar_work", [[["ref", 1], ["ref", 7]]]],
                ["scalar_work_slots_v1", [[1, 7], [7, 1], [1, 7]]],
                ["dict", 3, [["k", ["ref", 200]]]]]
        for row in rows:
            self.assertIsNotNone(_PACKED.fullmatch(json.dumps(row, separators=(",", ":"))))
        raw = json.dumps(rows, separators=(",", ":")).encode()
        for i in range(len(raw)):
            for byte in b'0-,"\\[]\x01':
                damaged = raw[:i]+bytes([byte])+raw[i+1:]
                page = dict(codec=CODEC, bytes=len(damaged), rows=len(rows), offset=0, chunks=["x"],
                            raw_chunks=[1], sha256=sha256(damaged).hexdigest())
                read = {"x": damaged}.__getitem__
                try:
                    full = decoded_page(page, read)
                except ValueError:
                    self.assertRaises(ValueError, decoded_page, page, read, indexed=True)
                else:
                    self.assertEqual(list(decoded_page(page, read, indexed=True)), full)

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
