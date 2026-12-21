from copy import deepcopy
import unittest

from tests.bench.v14_program_process import checked_path_support, checked_three_join_routes, three_join_paths


class SupportedPaths(unittest.TestCase):
    def test_read_positions_and_all_alternatives(self):
        a = [(8, 2), (9, 2), (7, 5), (0, 7), (0, 6), (2, 7), (4, 8)]
        b = [(2, 7), (5, 9), (2, 7), (4, 1)]
        c = [(1,), (7,), (7,)]
        inner = dict(shared=[(1, 0)], output=[0, 3], distinct=[])
        outer = dict(shared=[(1, 0)], output=[0], distinct=[])
        rows = a, b, c
        _, triples, _, _ = three_join_paths(rows, inner, outer)
        f = dict(rows=rows, middle=2, triples=triples, index=dict(first=[1, 2], last=[2, 3]),
                 support=dict(stopped=[4], excluded=[2], live=[[1, 2, 2], [3, 2, 2]]))
        checked_path_support(f, inner, outer, triples)
        checked_path_support(dict(f, triples=None, index=None), inner, outer, triples)
        self.assertEqual(len(triples), 8)
        for key, field, value in (("index", "last", [3]), ("index", "first", [1, 2, 3]),
                                  ("support", "stopped", [2]), ("support", "excluded", []),
                                  ("support", "live", [[1, 2, 2]])):
            bad = deepcopy(f)
            bad[key][field] = value
            with self.assertRaises(ValueError):
                checked_path_support(bad, inner, outer, triples)

    def test_backend_is_bound_to_version(self):
        plan = dict(ordinal=3, paired=False, binary=[], operands=None, output="a")
        checked_three_join_routes(plan, "indexed_paths", (40, 30, 1, 3), True, "a", alternate_backend="indexed_paths")
        with self.assertRaises(ValueError):
            checked_three_join_routes(plan, "galley", (40, 30, 1, 3), True, "a", alternate_backend="indexed_paths")
        with self.assertRaises(ValueError):
            checked_three_join_routes(plan, "indexed_paths", (40, 30, 1, 3), True, "a")
