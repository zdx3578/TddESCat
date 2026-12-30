from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v22_operational import digest
from tests.bench.v22_fibre_results import accounting, authenticated, masks


class FibreResults(unittest.TestCase):
    def test_committed_input_does_not_self_declare_its_identity(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"contract.json"
            path.write_bytes(b"{}")
            self.assertEqual(authenticated(path, digest({})), {})
            path.write_bytes(b'{"claim":true}')
            with self.assertRaises(ValueError):
                authenticated(path, digest({}))

    def test_old_demand_and_first_reader_are_distinct(self):
        c = dict(answer=1, generation=2)
        direct = dict(original={"cached": 1, "all_columns": 1}, full=[1], pair=True, novel_shape=False,
                      compare={"parent": 0, "same_rows": None})
        m = masks(c, direct, fresh=True, request=True, client=False)
        self.assertTrue(m["first_pair"])
        self.assertFalse(m["first_unserved_client"])
        self.assertFalse(m["first_no_global_key"])
        self.assertFalse(m["first_against_constant"])
        self.assertFalse(m["first_unseen_diagram"])
        for previous in (False, True):
            result = masks(c, direct, fresh=previous, request=False, client=True)
            self.assertFalse(result["first_pair"])
        expanded = masks(c, dict(direct, full=[]), fresh=True, request=True, client=True)
        self.assertTrue(expanded["first_no_global_key"])

    def test_positions_do_not_inflate_independent_support(self):
        results = accounting([("a", "u", "supported"), ("a", "u", "supported"),
                              ("a", "u", "refuted"), ("b", "u", "supported")])
        self.assertEqual(results["members"], Counter(supported=3, refuted=1))
        self.assertEqual(results["events"], 2)
        self.assertEqual(results["mixed"], 1)
