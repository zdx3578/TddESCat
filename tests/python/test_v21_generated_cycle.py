from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.bench.v21_generated_cycle import julia_sources, verify_frozen


class FrozenColumns(unittest.TestCase):
    def test_keeps_order_and_all_historical_bytes(self):
        with TemporaryDirectory() as folder:
            old = Path(folder) / "prior"
            new = Path(folder) / "trial"
            old.write_bytes(b"event\tcontext\n1\thold\n2\tunknown\n")
            correct = b"event\tcontext\tgenerated\n1\thold\tunknown\n2\tunknown\t1,2,4,5\n"
            new.write_bytes(correct)
            verify_frozen(old, new)
            for x in (correct.replace(b"hold", b"unknown"), correct.replace(b"generated", b"renamed"),
                      correct.replace(b"\t1,2,4,5", b"\t"), correct.replace(b"1\thold", b"2\thold"),
                      correct + b"3\thold\tunknown\n", correct.split(b"2\tunknown")[0]):
                with self.subTest(x=x), self.assertRaises(ValueError):
                    new.write_bytes(x)
                    verify_frozen(old, new)

    def test_include_graph_and_source_root(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            src = root / "julia/TddESCat/src"
            src.mkdir(parents=True)
            driver = src / "AdjacentEffects.jl"
            other = src / "Example.jl"
            driver.write_text('include("Example.jl")\n')
            other.write_text('include("AdjacentEffects.jl")\n')
            self.assertEqual(julia_sources(root), [driver.resolve(), other.resolve()])
            other.write_text('include("../Other.jl")\n')
            with self.assertRaisesRegex(ValueError, "Unexpected include"):
                julia_sources(root)
