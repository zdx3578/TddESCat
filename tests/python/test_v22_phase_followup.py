"""The paired check consumes independently verified streams, only after settlement."""
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.bench.v22_phase_followup import alignment, restored


class PairedQuestions(unittest.TestCase):
    @staticmethod
    def write(path, changes):
        with gzip.open(path, "wb") as raw:
            for step, (cmd, colours) in enumerate(changes):
                for kind, key, val in (("issued", "command", cmd), ("reply", "frame", colours)):
                    row = dict(kind=kind, step=step, value={key: val})
                    raw.write(json.dumps(row).encode()+b"\n")

    def test_same_command_without_identical_response_does_not_qualify(self):
        fixed = [([0, -1, -1], [1]), ([6, 1, 2], [1, 2, 1])]
        new = [([6, 2, 1], [1, 3, 1])]
        with TemporaryDirectory() as folder:
            a, b = Path(folder)/"a.gz", Path(folder)/"b.gz"
            self.write(a, fixed)
            self.write(b, fixed+new)
            self.assertEqual(alignment(a, b, 1)["commands"], [[6, 2, 1]])
            self.assertRaises(ValueError, alignment, a, b, 2)
            for visits in (fixed+fixed[1:], fixed+new+new, fixed[:1]+[([6, 1, 2], [1, 4, 1])]+new):
                self.write(b, visits)
                self.assertRaises(ValueError, alignment, a, b, 1)

    def test_same_path_with_another_proof_is_distinct_from_different_answer(self):
        plan = dict(phases=3, kind="product", proof=["e2", "e3"], words=[[4, [[1, 2, 3]]]])
        other = dict(plan, kind="interval", proof=["e5", "e6"])
        def review(x):
            rebound = dict(region=dict(options=[x], status="issued"))
            return restored([plan], rebound, {"e2": 2, "e3": 3, "e5": 5, "e6": 6}, 3, 7)
        self.assertEqual(review(other), dict(proof=[5, 6], kind="interval", same_path=True))
        self.assertFalse(review(dict(other, phases=4))["same_path"])
        self.assertFalse(review(dict(other, words=[]))["same_path"])
        self.assertRaises(ValueError, review, plan)


if __name__ == "__main__":
    unittest.main()
