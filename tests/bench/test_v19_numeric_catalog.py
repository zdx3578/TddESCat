import unittest

from tests.bench.v19_numeric_catalog import claim_count, work_count


class NumericInventoryTest(unittest.TestCase):
    def test_logical_record_count_is_not_palette_size(self):
        self.assertEqual(claim_count(["dict", 0, [[1, 2], [3, 4]]]), 2)
        block = ["scalar_claims", ["t"], ["a"], [[]], [0] * 37, [0] * 37]
        self.assertEqual(claim_count(block), 37)
        self.assertEqual(claim_count(block + [[1]]), 37)
        with self.assertRaises(ValueError):
            claim_count(block[:5] + [[0] * 36])
        with self.assertRaises(ValueError):
            claim_count(["answer_map", [1]])

    def test_repeated_queue_work_is_not_free(self):
        class Graph:
            @staticmethod
            def node(block):
                return block

            @staticmethod
            def vector(block):
                return block[3]

        self.assertEqual(work_count(Graph, ["array", 1, [2], ["x", "x"]]), 2)
        self.assertEqual(work_count(Graph, ["scalar_work", [[1, 2]] * 42]), 42)
        with self.assertRaises(ValueError):
            work_count(Graph, ["scalar_work", [[1, 2]] * 41 + [[1]]])
