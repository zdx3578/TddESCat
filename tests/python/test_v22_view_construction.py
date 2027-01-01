"""Finite relation laws and prefix tests. These are not game simulations."""
from itertools import product
from unittest import TestCase
from scripts import v22_view_construction as views


class FactorizationTests(TestCase):
    def test_every_refusal_has_a_collision(self):
        for arity in (1, 2, 3):
            valid, rejected = views.compile_views(arity)
            total = (1 + arity * (arity + 1)) * 2 ** (arity + 1)
            self.assertEqual(len(valid) + len(rejected), total)
            for _, _, (left, right) in rejected:
                self.assertEqual(left[0], right[0])
                self.assertNotEqual(left[1], right[1])

    def test_total_inverse_including_absence(self):
        tables = [views.encode_values(values) for values in product((None, 0, 1, 2), repeat=3)]
        plans, _ = views.compile_views()
        self.assertEqual(len(plans), 4)
        for plan, before, after in product(plans, tables, tables):
            code = plan.encode((before,), after, 7)
            self.assertEqual(plan.decode((before,), code, 7), after)

    def test_selector_and_projection_are_bound_by_data(self):
        first = views.encode_values(("a", "a", "a"))
        second = views.encode_values(("b", "b", "b"))
        target = views.encode_values(("a", "a", "c"))
        for primary, other, wanted in ((first, second, 0), (second, first, 1)):
            plans = list(views.propose_views((primary, other), target, 7))
            self.assertTrue(plans)
            for plan, result in plans:
                self.assertEqual(plan.missing, wanted)
                self.assertEqual(sum(result.values()), 4)
                self.assertEqual(plan.decode((primary, other), result, 7), target)

    def test_no_comparison_means_no_strict_support_reduction(self):
        for plan in views.compile_views(comparisons=False)[0]:
            self.assertIsNone(plan.missing)

    def test_reject_outside_image(self):
        reference = views.encode_values((0, 1))
        target = views.encode_values((1, 1))
        plan, encoded = next((plan, encoded) for plan, encoded in
                             views.propose_views((reference,), target, 3) if len(plan.payload) == 2)
        self.assertIsNone(plan.decode((target,), encoded, 3))
        self.assertIsNone(plan.decode((reference,), {(0, 0): 1}, 3))
        with self.assertRaises(ValueError):
            plan.decode((reference,), {(0, 1): 1, (0, 2): 1}, 3)
        with self.assertRaises(ValueError):
            plan.decode((reference,), {(0, 1): 4}, 3)


class SemanticTests(TestCase):
    def test_mutations_change_provable_projections(self):
        keep = (views.Selector(), (0, 1))
        columns = ((), (0,), (1,), (0, 1))
        self.assertEqual(views.RowOperation(2, (keep,)).invariants(), columns)
        swap = views.RowOperation(2, ((views.Selector(), (1, 0)),))
        self.assertEqual(swap.invariants(), ((),))
        copy = views.RowOperation(2, ((views.Selector(), (0, 0)),))
        self.assertEqual(copy.invariants(), ((), (0,)))
        sometimes = (views.Selector((0, 1)), (0, 1))
        otherwise = (views.Selector((0, 1), False), (0, 1))
        self.assertFalse(views.RowOperation(2, (sometimes,)).invariants())
        self.assertFalse(views.RowOperation(2, (keep, keep)).invariants())
        self.assertFalse(views.RowOperation(2, (keep,), merge=True).invariants())
        self.assertEqual(views.RowOperation(2, (sometimes, otherwise)).invariants(), columns)

    def test_joint_obstruction_with_equal_margins(self):
        before = views.encode_values(((0, 0), (1, 1)))
        after = views.encode_values(((0, 1), (1, 0)))
        identity = views.RowOperation(2, ((views.Selector(), (0, 1)),))
        proof = views.obstruction(before, after, 1, 2, identity)
        self.assertEqual(proof.fields, (0, 1))
        swap = views.RowOperation(2, ((views.Selector(), (1, 0)),))
        self.assertIsNone(views.obstruction(before, after, 1, 2, swap))

    def test_same_operation_drives_execution(self):
        binding = views.Binding((2,))
        swap = views.RowOperation(2, ((views.Selector(), (1, 0)),))
        self.assertEqual(binding.assemble({("p", "q"): ((0,),)}, swap), {("q", "p"): 1})
        self.assertIsNone(binding.assemble({("p", "q"): ((0,), (0,))}, swap))
        self.assertIsNone(binding.assemble({("p", "q"): ((2,),)}, swap))


class PrefixTests(TestCase):
    def test_binding_is_single_use(self):
        episode = views.Discovery((2,), (0, 0), order=2)
        with self.assertRaises(ValueError):
            episode.pay((1,), (0, 1))
        self.assertEqual(episode.ask((1,)), ())
        with self.assertRaises(ValueError):
            episode.ask((1,))
        with self.assertRaises(ValueError):
            episode.pay((2,), (0, 1))
        episode.pay((1,), None)
        with self.assertRaises(ValueError):
            episode.ask((1,))

    def test_invalid_input(self):
        for values in ((0,), (0, None)):
            with self.assertRaises(ValueError):
                views.Discovery((2,), values, order=1)

    def test_discovery_needs_an_obstruction(self):
        episode = views.Discovery((2,), (0, 1), order=2)
        episode.ask((1,))
        episode.pay((1,), (1, 0))
        self.assertFalse(episode.root.children)
        episode.ask((1,))
        episode.pay((1,), (1, 1))
        self.assertTrue(episode.root.children)
        episode.ask((1,))
        episode.pay((1,), (1, 1))
        self.assertTrue(any(node.children for node in episode.root.children))

    def test_opaque_renaming_and_unseen_future(self):
        for blank, filled in ((0, 1), ("white", "gold"), ("gold", "white")):
            initial = (blank,) * 6
            episode = views.Discovery((6,), initial, order=2)
            for end in range(1, 5):
                episode.ask(("issue",))
                episode.pay(("issue",), (filled,) * end + (blank,) * (6 - end))
            candidates = episode.ask(("issue",))
            expected = views.encode_values((filled,) * 5 + (blank,))
            self.assertEqual(views.agreement(candidates), expected)
            self.assertTrue(any(len(item.sources) == 4 for item in candidates))
            episode.pay(("issue",), initial)
            self.assertEqual(views.agreement(candidates), expected)

    def test_disagreement_is_not_a_vote(self):
        def proposal(value):
            return views.Proposal((), (), (), (), {value: 1})
        self.assertIsNone(views.agreement([proposal(3), proposal(3), proposal(7)]))
        self.assertIsNone(views.agreement([]))

    def test_transitive_read_dependencies(self):
        operation = views.compile_views()[0][0]
        cause = views.Obstruction(0, 1, (0,), (3,), 4, 2)
        later = views.Obstruction(4, 5, (), (), 3, 1)
        proposal = views.Proposal((operation, operation), (cause, later), (), (8, 13), {})
        self.assertEqual(proposal.source_frames(16),
                         (0, 1, 3, 4, 5, 6, 7, 8, 11, 12, 13, 15, 16))
        with self.assertRaises(ValueError):
            proposal.source_frames(12)

    def test_scope_breaks_on_a_new_counterexample(self):
        engine = views.Discovery((5,), ("a",) * 5, order=2)
        for values in ("baaaa", "bbaaa", "bbbbb"):
            engine.ask((0,))
            engine.pay((0,), tuple(values))
        self.assertTrue(engine.root.children)
        self.assertTrue(all([event for event, _ in child.histories[((), ())]] == [3]
                            for child in engine.root.children))
        self.assertTrue(all(child.cause.target == 1 for child in engine.root.children))
