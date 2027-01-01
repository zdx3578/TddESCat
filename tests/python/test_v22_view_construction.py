"""Finite relation laws and prefix tests. These are not game simulations."""
from itertools import product, combinations
from collections import Counter
from unittest import TestCase
from scripts import v22_view_construction as views


class FactorizationTests(TestCase):
    def test_every_split_has_a_collision(self):
        for arity in (1, 2, 3):
            valid, rejected, outside = views.derive_views(arity)
            self.assertFalse(outside)
            self.assertTrue(valid)
            for node in rejected:
                left, right = node.collision
                self.assertEqual(left[0], right[0])
                self.assertNotEqual(left[1], right[1])
                implicated = {node.rule.key(known + (target,))
                              for (known, written, _), target in node.collision if not written}
                outcomes = set()
                for child in node.alternatives:
                    self.assertTrue(set(node.rule.shapes) < set(child.shapes))
                    added = set(child.shapes) - set(node.rule.shapes)
                    self.assertEqual(len(added), 1)
                    outcomes.update(added)
                self.assertEqual(outcomes, implicated)

    def test_unwritten_start_and_recovery(self):
        valid, failures, _ = views.derive_views(1)
        self.assertEqual(len(valid), 4)
        self.assertEqual({node.payload for node in failures if not node.rule.shapes},
                         set(views.subsets(2)))
        for plan in valid:
            self.assertTrue(plan.test.accepts(("old", "new")))
            self.assertIn(1, plan.payload)
            self.assertEqual(plan.test.accepts(("old", "old")), plan.missing is None)

    def test_induced_predicates_go_beyond_one_pair(self):
        rows = tuple(product(range(3), repeat=3))
        rules = {tuple(True for _ in rows)}
        for first, second in combinations(range(3), 2):
            for flag in (False, True):
                rules.add(tuple((row[first] == row[second]) == flag for row in rows))
        valid, _, outside = views.derive_views(2)
        self.assertFalse(outside)
        self.assertEqual(len(valid), 24)
        self.assertEqual(sum(tuple(plan.test.accepts(row) for row in rows) not in rules
                             for plan in valid), 12)

    def test_context_for_inverse_uses_only_observable_columns(self):
        # All three observed columns are necessary on some inputs.
        examples = [(((0, 0, 1), False, ()), 1), (((0, 1, 1), False, ()), 0),
                    (((0, 1, 0), False, ()), 1)]
        self.assertIsNone(views.inverse_program(examples, False, False))
        program = views.inverse_program(examples, False, True)
        self.assertEqual(len(program.tests), 2)
        for (observed, _, _), target in examples:
            self.assertEqual(observed[program.index(observed)], target)
        self.assertIsNone(program.index((1, 1, 1)))
        for index in range(len(program.tests)):
            reduced = program.tests[:index] + program.tests[index+1:]
            self.assertLess(len({views.signature(row, reduced) for (row, _, _), _ in examples}), 3)

    def test_three_references_need_contextual_decoding(self):
        valid, _, outside = views.derive_views(3)
        self.assertFalse(outside)
        self.assertEqual(len(valid), 1728)
        split = Counter(bool(plan.missing and plan.missing.tests) for plan in valid)
        self.assertEqual(split, {False: 688, True: 1040})
        self.assertTrue(all(not plan.present.tests for plan in valid))
        joint = next(plan for plan in valid if plan.missing and plan.missing.tests)
        rows = list(product((None, 0, "x", "y", "z"), repeat=4))
        *known, target = tuple(views.encode_values(values) for values in zip(*rows))
        support = (1 << len(rows)) - 1
        code = joint.encode(known, target, support)
        self.assertEqual(joint.decode(known, code, support), target)

    def test_no_data_dependent_column_on_an_invisible_distinction(self):
        rows = [(((1, 2), False, ()), 1), (((1, 2), False, ()), 2)]
        self.assertIsNone(views.inverse_program(rows, False, True))
        rows = [(((1, 2), False, ()), 3)]
        self.assertIsNone(views.inverse_program(rows, False, True))

    def test_total_inverse_including_absence(self):
        tables = [views.encode_values(values) for values in product((None, 0, 1, 2), repeat=3)]
        plans, _, _ = views.derive_views()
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
                self.assertEqual(plan.missing.index(("a", "b")), wanted)
                self.assertEqual(sum(result.values()), 4)
                self.assertEqual(plan.decode((primary, other), result, 7), target)

    def test_no_comparison_means_no_strict_support_reduction(self):
        for plan in views.derive_views(comparisons=False)[0]:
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
        operation = views.derive_views()[0][0]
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

class EmptyPredictionTests(TestCase):
    def test_distinct_behaviors_and_no_future_terms(self):
        from tests.bench import v22_view_empty as diagnostic
        programs = diagnostic.complete_decoders(3)
        self.assertEqual(len(programs), 24)
        fixed = tuple(index for index, plan in enumerate(programs) if not plan.missing.tests)
        self.assertEqual(len(fixed), 3)
        visible = tuple(views.encode_values(row) for row in
                        ((0, 0, 1, 0, 0), (0, 0, 2, 1, 1), (0, 1, 1, 1, 2)))
        tables = diagnostic.outcome(programs, visible, 31)
        self.assertEqual(len({frozenset(row.items()) for row in tables}), 24)
        self.assertCountEqual([tables[index] for index in fixed], visible)
        self.assertIsNone(diagnostic.select(tables, fixed, [0] * len(tables)))
        answer = diagnostic.select(tables, range(len(tables)), [1] * 23 + [0])
        self.assertEqual(answer, tables[-1])

    def test_retrospective_coverage_cannot_score_an_abstention(self):
        from tests.bench import v22_view_empty as diagnostic
        from collections import defaultdict
        tables = (views.encode_values((0, 1)), views.encode_values((1, 0)))
        reports = defaultdict(Counter)
        distances = diagnostic.compare(tables, (0,), tables[0],
                                       {"fixed": tables[0], "all": None}, tables[1], 2, reports)
        self.assertEqual(distances, (2, 0))
        self.assertEqual(reports["after_only"]["changed_exclusive"], 1)
        self.assertEqual(reports["all"]["abstain"], 1)
        self.assertEqual(reports["all"]["right"], 0)
        self.assertEqual(reports["paired"]["changed_gained"], 0)
