import tempfile
import unittest
from pathlib import Path

from tests.bench.v21_recursive_references.reference import EFFEKT, decode, load, truth


class RecursiveReaders(unittest.TestCase):
    def test_incomplete_preserves_partial_support(self):
        rows = ["u", "v", "-", "u"]
        self.assertEqual(truth(rows, True, "cata"), ("2", ["u", "v"], ["F.", "Fu", "F-", "Fv", "Fu"]))
        self.assertEqual(truth(rows, False, "cata")[0:2], ("?", ["u", "v"]))
        self.assertEqual(truth([], False, "hylo"), ("?", [], ["U.", "F."]))
        self.assertEqual(truth([], True, "hylo"), ("0", [], ["U.", "F."]))

    def test_order_occurrence_and_extra_reply(self):
        def raw():
            return [x for name in EFFEKT for x in (name, "F .", "F u", "F u", "K u", "1")]
        self.assertEqual(decode(raw())["para"], truth(["u", "u"], True, "para"))
        changed = raw()
        changed.pop(2)
        self.assertNotEqual(decode(changed)["cata"], truth(["u", "u"], True, "cata"))
        changed = raw()
        changed[3], changed[1] = changed[1], changed[3]
        self.assertNotEqual(decode(changed)["cata"], truth(["u", "u"], True, "cata"))
        with self.assertRaises(ValueError):
            decode(raw() + ["1"])

    def test_duplicate_delivery(self):
        with tempfile.TemporaryDirectory() as d:
            recorded = Path(d) / "trace"
            recorded.write_text("1|solver|?|u|Uu,U.,F.,Fu\n" * 2)
            with self.assertRaises(ValueError):
                load(recorded)


if __name__ == "__main__":
    unittest.main()
