"""Counterfactual command suggestions have no dispatch or reward side effects."""
from itertools import combinations
import pickle
from random import Random
from types import SimpleNamespace
import unittest

from scripts.v22_meta_preview import Evidence, best, compare, groups, winner
from tests.bench.v22_method_preview import eligible
from tests.python.test_v22_meta_history import PATH, runner, step

A = (1, -1, -1)
B = (2, -1, -1)
CLICK = (6, 27, 58)


def item(address, price, extra=True):
    return Evidence(bytes([address]), ("method", address), (1, 2), price, extra)


class PairedPreviewTests(unittest.TestCase):
    def test_minimum_may_require_more_than_one_new_group(self):
        before = bytes(1)
        menu = {A: groups(before, [item(1, 1, False), item(2, 1, False)]),
                B: groups(before, [item(a, 1) for a in (1, 2, 3, 3, 3)])}
        trial = compare(before, menu)
        self.assertEqual(trial["without"]["command"], A)
        self.assertEqual(trial["with_methods"]["command"], B)
        self.assertEqual(len(trial["minimum"]), 3)
        self.assertEqual(trial["with_methods"]["eliminated"], 3)
        self.assertFalse(trial["authority"])
        # An identical clone cannot buy a second vote by quoting a lower price.
        clone = groups(before, [item(1, 1), item(1, 4, False), item(0, 1)])
        self.assertEqual(clone, (item(1, 4, False),))

    def test_minimum_against_exhaustive_subsets(self):
        rng, before = Random(42), bytes(1)
        changes = 0
        for _ in range(200):
            menu = {cmd: groups(before, [item(i, rng.randrange(1, 8), bool(rng.randrange(2)))
                                         for i in range(1, rng.randrange(2, 9))]) for cmd in (A, B)}
            result = compare(before, menu)
            if not result["different"]:
                continue
            changes += 1
            chosen = result["with_methods"]["command"]
            added = [e for e in menu[chosen] if e.extra]
            old = {cmd: tuple(e for e in options if not e.extra) for cmd, options in menu.items()}
            def wins(group):
                policies = dict(old)
                policies[chosen] = tuple(sorted((*old[chosen], *group), key=lambda e: e.work))
                picked = winner(best(cmd, items) for cmd, items in policies.items())
                rival = winner(best(cmd, items) for cmd, items in old.items() if cmd != chosen)
                return (picked and picked.command == chosen and
                        (rival is None or picked.rank[0] > rival.rank[0]))
            optimum = next(k for k in range(len(added)+1)
                           if any(wins(group) for group in combinations(added, k)))
            self.assertEqual(optimum, len(result["minimum"]))
        self.assertGreater(changes, 15)

    def test_same_endpoint_same_cost_cannot_displace_an_existing_command(self):
        trial = compare(bytes(1), {B: (item(1, 9, False),), A: (item(1, 9),)})
        self.assertEqual(trial["with_methods"]["command"], B)
        self.assertEqual(trial["tied_alternative"]["command"], A)
        self.assertFalse(trial["different"])
        self.assertFalse(trial["minimum"])

    def test_serialized_learning_state_and_actual_journal_unchanged(self):
        model, control = runner(), runner()
        for spec in PATH:
            objects = model.kernel, model.history, model.reader
            preimage = pickle.dumps(objects)
            first = model.preview((1, 2), (A, B, A))
            self.assertEqual(first, model.preview((1, 2), (A, B)))
            self.assertEqual(preimage, pickle.dumps(objects))
            self.assertEqual(model.stream.getvalue(), control.stream.getvalue())
            step(model, spec)
            step(control, spec)
        self.assertEqual(model.report(), control.report())
        self.assertEqual(model.stream.getvalue(), control.stream.getvalue())
        model.issue(A, (1, 2), model.kernel.before)
        with self.assertRaises(ValueError):
            model.preview((1,), (A,))

    def test_protection_unknown_click_binding_and_isolation(self):
        model = runner()
        result = model.preview((1, 2), [A, B], protected=[B])
        self.assertEqual(result["unknown"], (A,))
        self.assertIsNone(result["with_methods"])
        for action in (CLICK, (7, -1, -1), (1, 0, 0), (0, -1, -1)):
            with self.assertRaises(ValueError):
                model.preview((1, 6, 7), (action,))
        with self.assertRaises(ValueError):
            model.preview((2,), (A,))
        model.start((64, 64), bytes(4096))
        self.assertEqual(model.preview((6,), (CLICK,))["admitted"], (CLICK,))
        for click in ((6, -1, -1), (6, 64, 0), (6, 0, True)):
            with self.assertRaises(ValueError):
                model.preview((6,), (click,))
        prior = SimpleNamespace(menu=(1, 6, 7), width=64, height=64)
        self.assertEqual(eligible(prior, {}), (A,))
        self.assertEqual(eligible(prior, {CLICK: None}), (A, CLICK))
