"""Replay a single-member gzip stream with repeated revision columns."""
import gzip
from io import BytesIO
import json
import unittest
from unittest.mock import patch
import zlib

from scripts import v22_window_archive as archive


class DeflateSpans(unittest.TestCase):
    @staticmethod
    def blocks():
        vocab = [dict(code=letter, ports=["图像"*64], guard=[[letter, i]]) for i, letter in enumerate("abc")]
        ordered = [1, 2, 3, 1]*128
        slots = ordered*4 + ordered[:100]
        encoded = {}
        first = archive._Column(slots, vocab, encoded)
        second = archive._Column(list(reversed(slots)), vocab, encoded)
        # Same ordinals in a different vocabulary and at a different depth.
        other = archive._Column(slots, vocab[::-1], {})
        yield from archive.archive_chunks(dict(columns=[first, first, second, [first], other], suffix=None))

    def test_inflates_once_in_original_order_with_and_without_reuse(self):
        chunks = list(self.blocks())
        reference = b"".join(chunks)
        expected = json.loads(reference)["columns"]
        self.assertNotEqual(expected[0], expected[4])
        self.assertEqual(expected[0], expected[3][0])
        outputs = []
        calls = []
        compressor = zlib.compressobj

        def track(*args, **kwargs):
            obj = compressor(*args, **kwargs)
            if args[0] != 8:
                return obj

            class Observer:
                def compress(self, raw):
                    calls[-1] += 1
                    return obj.compress(raw)

                def flush(self, mode):
                    return obj.flush(mode)

            return Observer()

        for limit in (0, 8 << 20):
            out = BytesIO()
            calls.append(0)
            with patch.object(archive.zlib, "compressobj", track):
                archive.write_gzip(out, chunks, cache_bytes=limit)
            outputs.append(out.getvalue())
            inflater = zlib.decompressobj(wbits=31)
            self.assertEqual(inflater.decompress(outputs[-1])+inflater.flush(), reference)
            self.assertTrue(inflater.eof)
            self.assertFalse(inflater.unused_data)
            self.assertEqual(gzip.decompress(outputs[-1]), reference)
        self.assertGreater(calls[0], calls[1])
        self.assertEqual(outputs[0], outputs[1])
        with self.assertRaises(gzip.BadGzipFile):
            gzip.decompress(outputs[0][:-8]+bytes(8))

    def test_streamed_column_boundaries_and_one_based_slots(self):
        vocab = [dict(color="深蓝", size=3), dict(nodes=[2, 1]), 0]
        for n in (0, 1, 511, 512, 513, 1023, 1024, 1025, 2049):
            slots = [3 - i % 3 for i in range(n)]
            rows = [vocab[i - 1] for i in slots]
            for packed in (False, True):
                column = archive._Column(slots, vocab, {}, packed=packed)
                self.assertEqual(b"".join(column.chunks(4)), b"".join(archive._indented(rows, 4)))
                for bad in (0, -1, True, 4, 1.0):
                    invalid = archive._Column(slots+[bad], vocab, {}, packed=packed)
                    with self.assertRaisesRegex(ValueError, "ordinal"):
                        list(invalid.chunks(4))
            if n:
                raw = bytes(range(32)) * n
                digests = [raw[i:i+32].hex() for i in range(0, len(raw), 32)]
                self.assertEqual(b"".join(archive._DigestColumn(raw).chunks(8)),
                                 b"".join(archive._indented(digests, 8)))

    def test_block_sequence_needs_no_surrounding_ordinary_chunk(self):
        blocks = [item for item in self.blocks() if isinstance(item, archive._TermBlock)]
        self.assertGreater(len(blocks), 3)
        for chunks in ([], [b"ordinary"], blocks, [b"", *blocks, b""], [*blocks, b"end"]):
            stream = BytesIO()
            archive.write_gzip(stream, chunks)
            self.assertEqual(gzip.decompress(stream.getvalue()), b"".join(chunks))


class WindowPages(unittest.TestCase):
    @staticmethod
    def command(folder, version):
        from scripts.v21_collect import arguments, save
        launch = dict(window_storage=version)
        command = arguments("windows", "g", folder, folder, public=folder/"public", seal=launch)
        save(folder/"windows.command.json", dict(argv=command, returncode=0))
        return launch

    def test_legacy_gzip_contract_and_batch_totals_still_replay(self):
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.v21_collect import save
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            seal = self.command(root, "json-gzip-v1")
            original = b'{"windows":[{"original":true}]}\n'
            payload = gzip.compress(original, mtime=0)
            (root/archive.ARCHIVE).write_bytes(payload)
            proof = dict(format="json-gzip-v1", file=archive.ARCHIVE, bytes=len(payload), sha256=sha256(payload).hexdigest(),
                         json_bytes=len(original), json_sha256=sha256(original).hexdigest())
            row = dict(game="g", window_archive=proof)
            save(root/archive.METADATA, proof)
            output = BytesIO()
            self.assertEqual(archive.verify(root, seal, row, sink=output), proof)
            self.assertEqual(output.getvalue(), original)
            self.assertEqual(archive.summary([row])["format"], "json-gzip-v1")
            with self.assertRaises(ValueError):
                archive.verify(root, dict(window_storage=archive.FORMAT), row)
            newer = dict(game="h", window_archive=dict(proof, format=archive.FORMAT, pages=[]))
            with self.assertRaises(ValueError):
                archive.summary([row, newer])

    def test_pages_are_self_contained_and_verified_against_the_complete_stream(self):
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.v14_public_validation import publish_diagnostic
        from scripts.v21_collect import save
        from tests.python.test_revision_terms import RevisionTerms
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            seal = self.command(root, archive.FORMAT)
            public = root/"public"
            (public/"checks").mkdir(parents=True)
            source = public/"checks/c1.json"
            _, check = RevisionTerms.column_check()
            raw = json.dumps(check, ensure_ascii=False).encode()
            source.write_bytes(raw)
            page = archive.RevisionPage(public, "c1", "e", sha256(raw).hexdigest())
            report = dict(prefix="值" * archive.CHUNK, windows=[dict(revisions=page), [None, "null", page]],
                          extra=dict(revision_terms={}, revisions=[]), suffix=["图像"])
            plain = b"".join(archive.archive_chunks(report))
            target = root/archive.ARCHIVE
            proof = archive.publish(target, archive.archive_chunks(report, pack=True), publish_diagnostic)
            self.assertEqual((proof["json_bytes"], proof["json_sha256"]), (len(plain), sha256(plain).hexdigest()))
            self.assertEqual(len(proof["pages"]), 2)
            # A transfer may no longer have the original working directory.
            source.rename(public/"moved.json")
            material = target.read_bytes()
            transport = gzip.decompress(material)
            self.assertEqual(json.loads(transport)["extra"], report["extra"])
            self.assertLess(len(transport), len(plain))
            row = dict(game="g", window_archive=proof)
            output = root/"copy"
            self.assertEqual(archive.restore(root, seal, row, output), proof)
            self.assertEqual(output.read_bytes(), plain)
            with self.assertRaises(ValueError):
                archive.verify(root, dict(window_storage="json-gzip-v1"), row)
            first, second = proof["pages"]
            start, size, depth = first
            for fake in ([], [first], [second, first], [first, first], [[start+1, size, depth], second],
                         [[start, size, depth+2], second], [[start, size, True], second],
                         [[start, -1, depth]], [[0, 10**30, 0]], "bad"):
                altered = dict(proof, pages=fake)
                save(root/archive.METADATA, altered)
                with self.assertRaises(ValueError):
                    archive.restore(root, seal, dict(row, window_archive=altered), root/"tampered")
                self.assertFalse((root/"tampered").exists())
            # Even an altered outer SHA and valid gzip CRC cannot disguise
            # a changed spelling or a changed condition in the original JSON.
            for changed in (transport.replace("甲".encode(), "丙".encode(), 1),
                            transport.replace(b'"columns":[1,2,3]', b'"columns":[1,2,2]', 1),
                            transport.replace(b'"lineage":0', b'"lineage":1', 1)):
                self.assertNotEqual(transport, changed)
                payload = gzip.compress(changed)
                target.write_bytes(payload)
                altered = dict(proof, bytes=len(payload), sha256=sha256(payload).hexdigest())
                save(root/archive.METADATA, altered)
                with self.assertRaises(ValueError):
                    archive.restore(root, seal, dict(row, window_archive=altered), root/"tampered")
                self.assertFalse((root/"tampered").exists())
            self.assertEqual(list(root.glob(".windows-*")), [])

    @staticmethod
    def offers():
        ids = [f"{i % 43:064x}" for i in range(1025)]
        return [
            dict(source="endpoint", reason="test_endpoint_transform", action=dict(id=6, x=1, y=2),
                 subject=[None, "记录", ids, {}, 0], comparison_domain=dict(target=list(reversed(ids))), ready=False),
            dict(source="measurement", reason="distinguish_effect_definitions", action=dict(id=6, x=1, y=2),
                 subject=ids.copy(), comparison_domain=dict(target=ids.copy()), ready=True),
            dict(source="public_goal", reason="hold", subject="unchanged", action=dict(id=1)),
        ]

    def test_candidate_page_preserves_every_id_offer_and_original_after_restart(self):
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.v14_public_validation import publish_diagnostic
        from scripts.v21_collect import save
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            seal = self.command(root, archive.FORMAT)
            public = root/"public"
            (public/"decisions").mkdir(parents=True)
            (public/"blobs").mkdir()
            offers = self.offers()
            raw = json.dumps(offers).encode()
            decision = public/"decisions"/"c01.json"
            decision.write_bytes(raw)
            binary = bytes.fromhex("".join(offers[1]["subject"]))
            key = sha256(binary).hexdigest()
            blob = public/"blobs"/key
            blob.write_bytes(binary)
            compact = archive.candidate_page(offers, source=(public, "c01", sha256(raw).hexdigest()))
            self.assertEqual(compact.columns[0], key)
            self.assertEqual(len(compact.columns), 2)
            self.assertEqual(len(compact), len(offers))
            rebound = list(compact)
            self.assertEqual(rebound, offers)
            rebound[0]["subject"][2].pop()
            self.assertEqual(rebound[1]["subject"], offers[1]["subject"])
            self.assertEqual(list(compact), offers)
            original = b"".join(archive.archive_chunks(dict(a=dict(candidates=offers))))
            report = dict(a=dict(candidates=compact))
            self.assertEqual(b"".join(archive.archive_chunks(report)), original)
            blob.write_bytes(binary[:-1] + b"x")
            with self.assertRaisesRegex(ValueError, "blob changed"):
                list(archive.archive_chunks(report, pack=True))
            blob.write_bytes(binary)
            decision.write_bytes(raw + b" ")
            with self.assertRaisesRegex(ValueError, "decision changed"):
                list(archive.archive_chunks(report, pack=True))
            decision.write_bytes(raw)
            proof = archive.publish(root/archive.ARCHIVE, archive.archive_chunks(report, pack=True), publish_diagnostic)
            self.assertEqual((proof["json_bytes"], proof["json_sha256"]), (len(original), sha256(original).hexdigest()))
            self.assertEqual(len(proof["pages"]), 1)
            row = dict(game="g", window_archive=proof)
            save(root/"status.json", row)
            public.rename(root/"detached")
            restored = BytesIO()
            self.assertEqual(archive.verify(root, seal, row, sink=restored), proof)
            self.assertEqual(restored.getvalue(), original)

    def test_candidate_page_rejects_missing_unused_and_reordered_columns(self):
        offers = self.offers()
        compact = archive.candidate_page(offers)
        block, = compact.chunks(2, pack=True)
        original = json.loads(block)
        self.assertEqual(len(original["columns"]), 2)
        for ref in (-1, True, 2, 1, 0.0):
            edited = json.loads(block)
            edited["candidates"][0]["subject"][2][archive._COLUMN_REF] = ref
            with self.assertRaises(ValueError):
                list(archive._page_chunks(archive._encoded_page(edited), 2))
        for fields in (dict(columns=[]), dict(columns=original["columns"][:1]),
                       dict(columns=original["columns"]*2), dict(columns=["%%%"]),
                       dict(candidates=[]), dict(foreign=True)):
            with self.assertRaises(ValueError):
                list(archive._page_chunks(archive._encoded_page(dict(original, **fields)), 2))
        for literal in (["F"*64]*128, ["not a digest"]*129, ["0"*64]*63, {archive._COLUMN_REF: 0}):
            plain = [dict(reason="distinguish_effect_definitions", subject=literal)]
            self.assertIs(archive.candidate_page(plain), plain)
        offers[1]["subject"] = {archive._COLUMN_REF: 0}
        self.assertIs(archive.candidate_page(offers), offers)
