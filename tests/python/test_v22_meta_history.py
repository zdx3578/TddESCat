"""A paid edit may be recalled without sharing its empirical authority."""
from collections import Counter
from io import BytesIO
from random import Random
from types import SimpleNamespace
import unittest

from scripts.v22_meta_history import History
from scripts.v22_meta_kernel import Kernel
from scripts.v22_meta_session import Session
from scripts.v22_meta_writes import Extraction, GuardIndex, materialize, writes
from scripts.v22_view_construction import Binding
from tests.python.test_v22_meta_kernel import factor


PATH = [(1, [1, 0]), (2, [0, 2]), (1, [1, 2]), (2, [0, 3]),
        (1, [0, 3]), (2, [0, 4]), (1, [1, 4]), (2, [0, 5]), (1, [1, 5])]


def runner(**options):
    model = Session(SimpleNamespace(factor=factor), BytesIO(), live=False, **options)
    model.start((1, 2), bytes(2))
    return model


def step(model, spec):
    action, state = spec
    command = (action, -1, -1)
    peek = model.kernel.preview(command)
    predicates = model.reader.preview(peek) if model.reader else None
    sample = model.history.preview(peek, predicates).seal()
    model.issue(command, (1, 2), model.kernel.before)
    plan = model.history.pending
    if sample != plan.seal():
        raise AssertionError("preview and issuance differed")
    return plan, model.settle(command, True, (1, 2), (bytes(state),))


class GuardTests(unittest.TestCase):
    def test_counterexample_and_same_image_cache_do_not_need_subscriptions(self):
        with self.assertRaises(ValueError):
            GuardIndex(b"xx", factor, incremental="unsupported")
        book = GuardIndex(b"xx", factor, incremental="witness")
        guard = book.add(((0, 120, 0), (1, 120, 1)))
        for _ in range(4):
            self.assertTrue(book.test(guard, commit=True, cache={}))
            book.advance(b"xx", ())
        self.assertEqual(book.meter["unchanged_hits"], 3)
        book.advance(b"xy", ((1, 120, 121),))
        self.assertFalse(book.test(guard, commit=True, cache={}))
        book.advance(b"zy", ((0, 120, 122),))
        self.assertFalse(book.test(guard, commit=True, cache={}))
        self.assertEqual(book.meter["counterexample_hits"], 1)
        book.advance(b"xx", ((0, 122, 120), (1, 121, 120)))
        cache = {}
        self.assertTrue(book.test(guard, commit=False, cache=cache))
        self.assertNotEqual(guard.valid_at, book.version)
        self.assertTrue(book.test(guard, commit=True, cache={}))
        self.assertFalse(book.subscribers)
        book.verify()

    def test_only_total_writes(self):
        grid = Binding((1, 2))
        first = ((2, 9, 0), grid.keys[0])
        self.assertEqual(writes(grid, [first]), ((0, 2, 9),))
        self.assertIsNone(writes(grid, [first, first]))
        self.assertIsNone(writes(grid, [first, ((1, 2, 0), (1, 5))]))
        with self.assertRaises(ValueError):
            materialize(bytes([3, 2]), ((0, 2, 9),))
        book = GuardIndex(bytes([2, 3]), factor)
        for invalid in ((), ((1, 1, 2), (0, 3, 2)), ((0, 3, 3),), ((2, 4, 3),)):
            with self.assertRaises(ValueError):
                book.add(invalid)
        with self.assertRaises(ValueError):
            book.advance(bytes(2), ())
        with self.assertRaises(ValueError):
            book.advance(bytes([7, 3]), ((0, 2, 3), (0, 3, 7)))

    def test_native_failure_stops_compilation(self):
        bad = GuardIndex(bytes(3), lambda x, y: None)
        with self.assertRaises(ValueError):
            bad.add(((0, 0, 1),))
        self.assertFalse(bad.tables)

    def test_only_independent_traces_create_a_rebindable_method(self):
        learned = Extraction()
        left = ((1, 2, 3), (2, 2, 4))
        right = ((3, 2, 3), (4, 2, 4))
        learned.observe("family", left, (1,), 2)
        learned.observe("family", right, (2,), 3)
        self.assertEqual(learned.meter["overlap"], 1)
        learned.observe("family", right, (3,), 4)
        template = learned.templates["family", 2]
        self.assertEqual(template.bind(((5, 2, 3), (6, 2, 4))), (5, 6))
        self.assertIsNone(template.bind(((5, 7, 3), (6, 2, 4))))
        learned.forget(2)
        self.assertFalse(learned.templates)

    def test_dense_and_sparse_changes_witness_reopening_and_alias_release(self):
        before, rng = bytes(12), Random(391)
        book = GuardIndex(before, factor)
        lines = [book.add(tuple((j, 0, 1) for j in range(i, 12))) for i in range(11)]
        alias = book.add(lines[0].rows)
        self.assertIs(alias, lines[0])
        for epoch in range(80):
            cache = {}
            for t in (*lines, alias):
                expected = all(before[i] == old for i, old, _ in t.rows)
                self.assertEqual(book.test(t, commit=True, cache=cache), expected)
            book.verify()
            snapshot = book.meter.copy(), [(t.scanned, t.hits, t.updates, t.witness) for t in lines]
            for t in lines:
                book.test(t, commit=False, cache={})
            self.assertEqual(snapshot, (book.meter, [(t.scanned, t.hits, t.updates, t.witness)
                                                     for t in lines]))
            after = bytes(12) if epoch < 6 else bytes(rng.randrange(4) for _ in before)
            delta = tuple((i, v, after[i]) for i, v in enumerate(before) if v != after[i])
            book.advance(after, delta)
            before = after
        self.assertGreater(book.meter["index_lookups"], 0)
        self.assertGreater(book.meter["coalesced"], 0)
        book.drop(alias)
        self.assertEqual(alias.users, 1)
        for t in lines:
            book.drop(t)
        self.assertFalse(book.subscribers)
        with self.assertRaises(ValueError):
            book.test(alias, commit=False, cache={})


class RecoveryTests(unittest.TestCase):
    def test_reactive_preconditions_and_failed_authority(self):
        m = runner()
        ledger = [step(m, x) for x in PATH]
        self.assertEqual(ledger[2][0].answers["replay"], bytes([0, 2]))
        self.assertEqual(ledger[4][0].answers["split"], bytes([1, 3]))
        refuted = ledger[4][0].picks["split"].experience.claim
        self.assertEqual((refuted.confirmed, refuted.refuted), (3, 5))
        self.assertEqual(ledger[6][1]["recall"]["demand"]["task"], "retrieve")
        self.assertTrue(ledger[6][1]["recall"]["demand"]["prior"])
        self.assertTrue(m.history.awake)
        self.assertNotEqual(ledger[8][0].answers["split"], ledger[8][0].answers["replay"])
        m.history.withdraw(1)
        self.assertTrue(all(1 not in e.roots for items in m.history.levels.values()
                            for entries in items.values() for e in entries))
        self.assertEqual(refuted.refuted, 5)
        self.assertIn(5, {p.claim.refuted for p in m.history.proofs.values()})
        self.assertFalse(m.history.credit)
        self.assertEqual(m.report()["authority"], False)

    def test_complete_transcript_and_future_state_are_equal(self):
        a, b, c = runner(incremental=True), runner(incremental=False), runner(incremental="witness")
        for spec in PATH:
            for m in (a, b, c):
                step(m, spec)
                m.history.index.verify()
            self.assertEqual(c.digest.digest(), b.digest.digest())
            self.assertEqual(a.digest.digest(), b.digest.digest())
            self.assertEqual([(k, p.credit.seal(), p.claim.samples) for k, p in a.history.proofs.items()],
                             [(k, p.credit.seal(), p.claim.samples) for k, p in b.history.proofs.items()])
            self.assertEqual(a.history.awake, b.history.awake)
        self.assertEqual(a.stream.getvalue(), b.stream.getvalue())
        self.assertLess(a.history.index.meter["comparisons"], b.history.index.meter["comparisons"])
        self.assertGreater(a.history.index.meter["counterexample_hits"], 0)
        self.assertEqual(b.history.index.meter["coalesced"], 0)

    def test_stale_previews_command_isolation_and_reset(self):
        model = runner()
        step(model, PATH[0])
        old = model.history
        model.issue((2, -1, -1), (1, 2), model.kernel.before)
        with self.assertRaises(ValueError):
            old.withdraw(1)
        with self.assertRaises(ValueError):
            old.issue(model.ticket)
        model.settle((2, -1, -1), False, (1, 2), (bytes(2),))
        self.assertIsNot(old, model.history)
        self.assertFalse(model.history.levels)
        with self.assertRaises(ValueError):
            model.history.preview(model.kernel.preview((7, -1, -1)))
        model.issue((7, -1, -1), (1, 2), bytes(2))
        result = model.settle((7, -1, -1), False, (1, 2), (bytes(2),))
        self.assertNotIn("recall", result)
        self.assertFalse(old.pending)

    def test_no_payment_without_corresponding_kernel(self):
        k = Kernel((1, 2), bytes(2), factor)
        learner = History(k, factor)
        with self.assertRaises(ValueError):
            learner.issue(k.preview((1, -1, -1)))
        plan = learner.issue(k.ask((1, -1, -1)))
        with self.assertRaises(ValueError):
            learner.settle(plan, {}, ())
        self.assertEqual(learner.meter, Counter())
