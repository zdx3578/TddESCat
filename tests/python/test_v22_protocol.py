"""Wire specification and sealed clients must stay in lockstep."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.v21_action_category import (ACTION_AUTHORITY_WIDTHS, ACTION_OPERATIONS,
                                         ACTION_PROTOCOL, ACTION_SHAPES)
from scripts.v22_protocol import PACKAGE, ROOT, declaration, generate, handlers, parse


class ProtocolTests(TestCase):
    def test_current_tree(self):
        spec = generate()
        self.assertEqual(spec.version, ACTION_PROTOCOL)
        self.assertEqual(list(spec.operations), ACTION_OPERATIONS)
        self.assertEqual(spec.authority, ACTION_AUTHORITY_WIDTHS)
        self.assertEqual(spec.shapes, ACTION_SHAPES)
        self.assertEqual(dict(zip(spec.operations, spec.shapes, strict=True))["order_covers"], (1, 0, 1, 1))
        self.assertEqual(len(spec.operations), len(set(spec.operations)))

    def test_malformed_declarations(self):
        rows = (ROOT/PACKAGE/"protocol.tsv").read_text()
        for before, bad in [("1\tmatches", "2\tmatches"), ("2\tcover", "2\tmatches"),
                            ("authority\t11", "authority\t0"), ("4\tvisible\t1", "4\tvisible\t65"),
                            ("1\tmatches\t1\t*\t2", "1\tmatches\t1\t*\tn-1"),
                            (f"version\t{ACTION_PROTOCOL}", f"version\t0{ACTION_PROTOCOL}"), ("1\tmatches", '1\t";QUIT;')]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse(rows.replace(before, bad, 1))

    def test_generated_regions_are_the_only_changes(self):
        spec = generate()
        paths = [PACKAGE/"protocol.tsv", *declaration(spec)]
        with TemporaryDirectory() as output:
            tmp = Path(output)
            for path in paths:
                (tmp/path).parent.mkdir(parents=True, exist_ok=True)
                (tmp/path).write_bytes((ROOT/path).read_bytes())
            original = tmp/PACKAGE/"protocol.tsv"
            original.write_text(original.read_text().replace(f"version\t{spec.version}", f"version\t{spec.version + 1}"))
            with self.assertRaisesRegex(ValueError, "stale protocol"):
                generate(tmp)
            self.assertEqual(generate(tmp, write=True).version, spec.version + 1)
            self.assertEqual(generate(tmp).version, spec.version + 1)
            original.write_bytes((ROOT/PACKAGE/"protocol.tsv").read_bytes())
            self.assertEqual(generate(tmp, write=True), spec)
            for path in paths:
                self.assertEqual((tmp/path).read_bytes(), (ROOT/path).read_bytes())

    def test_missing_decoder_and_bypassed_initial_width(self):
        spec = generate()
        source = (ROOT/PACKAGE/"bin/serve.g").read_text()
        for before, after in [('if op="matches"', 'if op="cover"'),
                              ('op="finite"', 'op="extra"'),
                              ('ACRead(stream,initial)', 'ACRead(stream,2)')]:
            with self.subTest(after=after), self.assertRaises(ValueError):
                handlers(source.replace(before, after, 1), spec)
