"""Check finite model relations against enumeration of all readable words."""

import unittest
from itertools import product
from tests.bench.check_real_public import comparison_scores, joint_survivor_graph


class JointModelSets(unittest.TestCase):
    def test_compressed_exact_relation_preserves_every_word(self):
        domain = [[0, 1]] * 2
        values = tuple(product((0, 1, None), repeat=2))
        for pair in product(values, repeat=2):
            graph = joint_survivor_graph([dict(values=x) for x in pair], domain)
            expected_words = 0
            for word in product(*domain):
                members = [i for i, row in enumerate(pair, 1)
                           if all(v is None or v == x for v, x in zip(row, word))]
                node = 1
                for layer, symbol in zip(graph["layers"], word, strict=True):
                    if not node:
                        break
                    node = layer[node-1][symbol]
                self.assertEqual(graph["terminals"][node-1] if node else [], members)
                expected_words += bool(members)
            self.assertEqual(int(graph["paths_hex"], 16), expected_words)

    def test_unread_model_survives_parallel_edges(self):
        rows = [dict(values=[x]*65) for x in (0, 1, None)]
        domain = [[0, 1]]*65
        graph = joint_survivor_graph(rows, domain)
        self.assertEqual(graph["edges"], 384)
        self.assertEqual(int(graph["paths_hex"], 16), 1 << 65)
        for limit in (dict(max_states=2), dict(max_reads=graph["reads"]-1), dict(max_edges=383)):
            self.assertIsNone(joint_survivor_graph(rows, domain, **limit))

    def test_matching_families_do_not_make_readers_interchangeable(self):
        def row(i):
            reader = dict(reader=i, family="count", window="final", phase=-1, required=False)
            science = dict(domain="same", status="compared", conditional=1, guaranteed=0, readers=[reader])
            return dict(goal=None, science=science)
        self.assertEqual(comparison_scores([row(1), row(1)], [0, 0], compact=True), ("conditional_exclusions", [1, 1]))
        self.assertEqual(comparison_scores([row(1), row(2)], [1, 1], compact=True), ("fair_service", [0, 0]))
