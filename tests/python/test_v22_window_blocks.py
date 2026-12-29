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

    def test_block_sequence_needs_no_surrounding_ordinary_chunk(self):
        blocks = [item for item in self.blocks() if isinstance(item, archive._TermBlock)]
        self.assertGreater(len(blocks), 3)
        for chunks in ([], [b"ordinary"], blocks, [b"", *blocks, b""], [*blocks, b"end"]):
            stream = BytesIO()
            archive.write_gzip(stream, chunks)
            self.assertEqual(gzip.decompress(stream.getvalue()), b"".join(chunks))
