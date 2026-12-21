"""Published checkpoints before and after the marginal and attribution fields."""
import unittest

from scripts.v18_numeric_dispatch import DispatchGraph


class DispatchLayouts(unittest.TestCase):
    def graph(self, active, guard, *, marginal=False):
        graph = object.__new__(DispatchGraph)
        graph.size = graph.width = 5
        graph.types = [["type", "ActiveMechanism"], ["type", "GuardSearch"]]
        graph.pages = {0: [
            ["struct", 1, ["rule", ["ref", 2], None, None, None, ["ref", 3], None][:active]],
            ["struct", 2, [None]*9 + [["ref", 4]]*(guard-9)],
            ["dict", None, [[1, 2]] if marginal else []],
            ["array", None, [1], [["ref", 5]], None],
            ["named", ["source"], ["event"]],
        ]}
        return graph

    def test_archived_and_live_records(self):
        for active, guard in ((5, 9), (6, 9), (6, 10)):
            graph = self.graph(active, guard)
            model = graph.active_mechanism(["ref", 1])
            self.assertEqual(len(graph.count_guard(model)), guard)
            if guard == 10:
                self.assertEqual(len(graph.count_guard(model, paired=True)), guard)
            else:
                with self.assertRaises(ValueError):
                    graph.count_guard(model, paired=True)

    def test_incompatible_or_unaccounted_fields(self):
        for graph in [self.graph(7, 10), self.graph(5, 10), self.graph(6, 11),
                      self.graph(6, 10, marginal=True)]:
            with self.assertRaises(ValueError):
                graph.count_guard(graph.active_mechanism(["ref", 1]))
        graph = self.graph(6, 10)
        graph.pages[0][-1][0] = "tuple"
        with self.assertRaises(ValueError):
            graph.count_guard(graph.active_mechanism(["ref", 1]))
