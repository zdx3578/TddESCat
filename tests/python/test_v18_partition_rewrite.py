"""Interface identities and incidences on finite directed graphs."""
from copy import deepcopy
from itertools import permutations
import unittest

from tests.bench.v14_numeric_process import checked_partition_interface


class PartitionRewriteTests(unittest.TestCase):
    def test_vertex_renaming_preserves_the_reader_and_all_bindings(self):
        for e, f, g, a, b, out, reader in permutations(range(1, 8)):
            graph = dict(events=[e, f, g], classes=[a, b], output=out, reader=reader,
                         edges=sorted([[e, b], [f, a], [g, b], [a, out], [b, out], [out, reader]]))
            checked_partition_interface(dict(version=1, graph=graph), [2, 1, 2])

    def test_rejects_merging_rebinding_and_dangling_edges(self):
        proof = dict(version=1, graph=dict(events=[1, 2, 3], classes=[4, 5], output=6, reader=7,
                                          edges=[[1, 4], [2, 5], [3, 4], [4, 6], [5, 6], [6, 7]]))
        for alteration in (dict(reader=6), dict(events=[1, 2, 2]), dict(classes=[5, 4]),
                           dict(edges=proof["graph"]["edges"][:-1])):
            wrong = deepcopy(proof)
            wrong["graph"].update(alteration)
            with self.assertRaises(ValueError):
                checked_partition_interface(wrong, [1, 2, 1])
