import unittest

from tests.bench.v22_reader_audit import expected, matrix, predict, subprogram, table


class ProgramContracts(unittest.TestCase):
    def test_tied_oriented_projection(self):
        query = dict(members=[[1, 3], [2, 4], [3, 3]], click=[2, 3])
        self.assertEqual(expected(4, 14, query), (-1, 0, 0, -1, 1, 0))
        self.assertEqual(expected(4, 17, query), (-1, 0, 3, 0, -1, 2, 1, 0, 1))
        self.assertEqual(expected(4, 15, query), (0, 1, 1, 0, 1, 0))
        self.assertEqual(expected(0, 13, query), (0,))
        self.assertEqual(expected(4, 12, query), (1,))
        self.assertIsNone(table([(1,), (1,)], [0, 1]))

    def test_phases_and_typing(self):
        item = dict(members=[[0, 0]], click=[1, 1], before=[2], answer=[3])
        with self.assertRaisesRegex(ValueError, "future"):
            predict(None, {}, [item])
        self.assertEqual(matrix([item], [(2, 0, 0)]), [[1, 1], [1], [0, 0], [1, 1, 1], (2, 0, 0)])
        for graph in ([(1, 1, 0)], [(18, 0, 0)], [(1, 2, 0)], [(1, -1, 0)]):
            with self.assertRaises(ValueError):
                subprogram(graph, 1)

    def test_orphan_sharing_removed_from_rebound_slice(self):
        graph = [(1, 0, 0), (2, 0, 0), (3, 2, 1), (4, 3, 0), (5, 3, 0), (8, 5, 0),
                 (9, 3, 6), (14, 7, 0)]
        _, program, ids = subprogram(graph, 8)
        self.assertEqual(ids, {1, 2, 3, 5, 6, 7, 8})
        self.assertEqual(program[3:], [(5, 3, 0), (8, 4, 0), (9, 3, 5), (14, 6, 0)])
