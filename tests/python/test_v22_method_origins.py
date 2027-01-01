from types import SimpleNamespace
import unittest

from tests.bench import v22_method_origins as m


def example(label, site, amount, sources=None, via=None):
    return dict(
        id=label,
        event=site,
        site=site,
        program=[["add", ["get", 0], ["lit", amount]]],
        sources=sources or [site],
        via=via,
    )


class OriginAudit(unittest.TestCase):
    def test_tied_inputs_and_parameters(self):
        x = ["lit", 1]
        y = ["lit", 9]
        self.assertEqual(
            m.generalization([x, x, y], [y, y, x]),
            [["bind", 0], ["bind", 0], ["bind", 1]],
        )
        self.assertIsNone(m.generalization([x], [x]))
        with self.assertRaises(ValueError):
            m.generalization([["get", 1]], [["get", 0]])
        self.assertNotEqual(
            m.typed(dict(detailed=True, template=[x])),
            m.typed(dict(detailed=False, template=[x])),
        )

    def test_recursive_ancestry_and_revocation(self):
        table = m.Pairing()
        self.assertFalse(table.teach(example("a", 1, 4), False))
        (first,) = table.teach(example("b", 2, 3), False)
        self.assertFalse(table.teach(example("c", 3, 8, [1, 2, 3], first), False))
        self.assertEqual(table.counts["recursive/overlap"], 2)
        births = table.teach(example("d", 4, 7), False)
        (child,) = [k for k, v in births.items() if v["depth"] == 2]
        self.assertEqual(table.active[child]["parents"], ["c", "d", first])
        self.assertIn(child, table.retire("a"))
        self.assertNotIn(first, table.active)
        self.assertNotIn("c", table.proofs)
        self.assertEqual(len(table.active), 1)
        self.assertFalse(table.retire("a"))

    def test_first_example_can_hide_a_disjoint_peer_without_teaching_it(self):
        table = m.Pairing()
        table.teach(example("a", 1, 4), False)
        (first,) = table.teach(example("b", 2, 3), False)
        table.teach(example("c", 3, 8, [1, 2, 3], first), False)
        table.teach(example("hidden", 3, 7), False)
        self.assertFalse(table.teach(example("e", 4, 8, [1, 2, 4], first), False))
        self.assertEqual(table.omission_counts["distinct_literals"], 1)
        self.assertEqual(table.witnesses["distinct_literals"]["first"], "hidden")
        table.retire("hidden")
        self.assertFalse(table.teach(example("f", 5, 1, [1, 2, 5], first), False))
        self.assertEqual(table.omission_counts["distinct_literals"], 1)
        self.assertEqual(table.counts["recursive/created"], 0)

    def test_relabelled_template_does_not_make_new_origins(self):
        methods = {
            k: dict(
                detailed=False,
                template=[["get", 1]],
                distinct=True,
                old=False,
                parents=["p", k + "-other"],
            )
            for k in ("u", "v")
        }
        book = SimpleNamespace(
            plan={"learn": {"trial": dict(evidence=[3], paths=[["u", "v"]])}},
            events={3: "training"},
            methods=methods,
            roots={"u": {"x", "y"}, "v": {"x", "z"}},
        )
        row = dict(
            plan="trial", input="test", method="u", alternatives=["u", "v"], fresh=True
        )
        result = m.dependencies(row, book, set(), True)
        self.assertTrue(result["separate"])
        self.assertEqual(result["shared_parents"], ["p"])
        self.assertEqual(result["shared_inputs"], ["x"])
        self.assertEqual(len(result["signatures"]), 1)
        self.assertFalse(m.dependencies(row, book, {"z"}, True)["separate"])
        self.assertFalse(m.dependencies(row, book, set(), False)["separate"])
        book.roots["v"].add("test")
        self.assertFalse(m.dependencies(row, book, set(), True)["separate"])
