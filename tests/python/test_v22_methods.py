"""Independent program recovery, adversarial receipts and graph edits."""
from copy import deepcopy
from itertools import product
import unittest

from scripts.v22_methods import ROOT_GRAPH, definition, issue, modify
from tddesc_tools.toolchain import runtime_config
from tests.bench.v22_gain_tasks import bind, consume, Observation, problem
from tests.bench.v22_method_audit import revision, verify
from tests.bench.v22_partition_audit import kernel, ROOT


class GeneratedPrograms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = kernel(runtime_config(ROOT).with_name("action-category.toml"))
        cls.ask, cls.metrics = cls.worker.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.worker.__exit__(None, None, None)

    def setUp(self):
        columns, origin = bind([(0, 1, 1, 0), (4, 3, 3, 4), (5, 1, 1, 5), (1, 2, 3, 4)])
        self.q = dict(group=[1, 1, 2, 2], answer=[1, 2, 2, 1], columns=columns, origin=origin,
                      sites=[17, 21, 33, 66], witness=[0, 1])

    def compute(self, graph, question=None):
        q = question or self.q
        result = issue(type(self).ask, graph, q, proof=True)
        verify(graph, q, result)
        self.assertEqual(result["gains"], issue(type(self).ask, graph, q, proof=False)["gains"])
        return result

    def next_graph(self, graph):
        rows = [self.compute(graph)]
        change = modify(type(self).ask, graph, rows)
        revision(graph, rows, change)
        forged = dict(change, evidence="changed")
        with self.assertRaises(ValueError):
            revision(graph, rows, forged)
        return change["graph"]

    def test_two_edits_all_ties_and_finite_exhaustion(self):
        g1 = self.next_graph(ROOT_GRAPH)
        g2 = self.next_graph(g1)
        self.assertEqual(self.next_graph(g2), g2)
        self.assertEqual([self.compute(g)["work"]["nodes"] for g in [ROOT_GRAPH, g1, g2]], [16, 8, 6])
        for graph in [ROOT_GRAPH, g1, g2]:
            _, used = consume(self.q, self.compute(graph)["gains"])
            self.assertEqual(used["ties"], self.q["sites"])
            self.assertEqual(used["address"], 17)
            for goals in product([1, 2], repeat=4):
                self.compute(graph, dict(self.q, answer=goals))

    def test_compact_definition_is_lossless_and_does_not_cache_answers(self):
        first = self.next_graph(ROOT_GRAPH)
        graphs = [ROOT_GRAPH, first, self.next_graph(first)]
        self.assertEqual(len({definition(g) for g in graphs}), 3)
        for graph in [*graphs, *reversed(graphs)]:
            for q in [self.q, dict(self.q, group=[1, 1, 1, 1], answer=[1, 2, 3, 4])]:
                row = self.compute(graph, q)
                body = [[len(q["origin"]), 1], [len(graph)], [v for row in graph for v in row], q["group"], q["answer"],
                        [len(q["columns"])], [v for col in q["columns"] for v in col], q["origin"]]
                old = type(self).ask(41, 4, "gain_program", body)
                body[:3] = [[len(q["origin"]), 3], [definition(graph)]]
                compact = type(self).ask(41, 4, "gain_program", body)
                self.assertEqual(old[:2]+old[4:], compact[:2]+compact[4:])
                self.assertEqual(old[4:8], row["gains"])
        for malformed in ([], [[1, 2]], [[0, 0, 16]], [[-1, 0, 0]], [[1, 0, True]], ROOT_GRAPH*3):
            with self.assertRaises(ValueError):
                definition(malformed)

    def test_loss_of_definition_or_obligation_is_not_a_speedup(self):
        graph = self.next_graph(self.next_graph(ROOT_GRAPH))
        result = self.compute(graph)
        for field in ("gains", "counts", "read_map", "terms", "term_map", "profile"):
            altered = deepcopy(result)
            altered[field].pop()
            with self.assertRaises((ValueError, IndexError)):
                verify(graph, self.q, altered)
        for offset in (0, 1, 2):
            altered = deepcopy(graph)
            altered[-1][offset] += 1
            with self.assertRaises(ValueError):
                verify(altered, self.q, result)

    def test_published_profiles_rebuild_from_the_original_receipts(self):
        from scripts.v22_publish_gain import release
        payload = release(ROOT/"tests/fixtures/v22_gain_proof")
        self.assertEqual(payload, (ROOT/"gap/ActionCognition/gap/gain.proof").read_bytes())
        body = [[len(self.q["origin"])], self.q["group"], self.q["answer"], [len(self.q["columns"])],
                [x for col in self.q["columns"] for x in col], self.q["origin"]]
        self.assertEqual(type(self).ask(44, 4, "gain_select", body), [2, 6, 2, 1, 2, 3, 4])

    def test_retire_descendants_only(self):
        from scripts.v22_method_trials import withdrawal
        roots = [dict(closed="a", review="b", generator="child", consumed="use1"),
                 dict(closed="c", review="d", generator="grandchild", consumed="use2")]
        one, two = withdrawal(roots)
        self.assertTrue({"child", "grandchild", "use1", "use2"} <= set(one["retired"]))
        self.assertEqual(set(two["retired"]), {"c", "grandchild", "use2"})
        self.assertIn("answer-0", one["retained"])
        self.assertIn("answer-1", two["retained"])

    def test_consumption_wakes_only_remaining_conflicts(self):
        rows = [Observation(i, (1, 1), bytes([a, b]), (i,))
                for i, (a, b) in enumerate(((1, 1), (1, 2), (2, 1), (1, 1)))]
        answer = [1, 2, 3, 4]
        group = [1]*4
        for expected in (1, 0):
            q, _ = problem(group, answer, rows)
            group, choice = consume(q, self.compute(ROOT_GRAPH, q)["gains"])
            self.assertEqual(choice["address"], expected)
        self.assertEqual(problem(group, answer, rows), (None, 1))
