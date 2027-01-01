"""Finite algebra and payment contracts. These are not simulated game outcomes."""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from itertools import product
import json
import random
from tempfile import TemporaryFile
import unittest

from scripts.v22_meta_factor import Agenda, FactorSearch, Router
from scripts.v22_meta_kernel import Kernel, Offer, Ticket, obligation, surface, transition
from scripts.v22_meta_session import Session
from scripts.v22_relational_learner import Descent
from scripts.v22_view_construction import Binding, project, subsets

COMMAND = (2, -1, -1)


def factor(inputs, outputs):
    return outputs if len(set(inputs)) == len(set(zip(inputs, outputs))) else None


def position(index):
    return bytes(int(i == index) for i in range(100))


class AlgebraTests(unittest.TestCase):
    def test_all_minima_and_learned_pruning(self):
        solver = FactorSearch(Descent(factor), Router(7), Counter())
        roles = tuple(product(range(2), repeat=3))
        origin = tuple((role, (0,)) for role in roles)
        for values in product(range(2), repeat=len(roles)):
            target = tuple((role, (value,)) for role, value in zip(roles, values))
            actual, cuts = solver.solve(origin, target)
            good = []
            for fields in subsets(3):
                inputs = [project(role, fields) for role in roles]
                if factor(inputs, values) and not any(set(item) <= set(fields) for item in good):
                    good.append(fields)
            self.assertEqual(sorted(good), sorted(law.fields for law in actual))
            for fields, (left, right), mask in cuts:
                self.assertEqual(project(roles[left], fields), project(roles[right], fields))
                self.assertNotEqual(values[left], values[right])
                self.assertTrue(mask)
        self.assertTrue(solver.meter["probe_rejected"])
        self.assertTrue(solver.meter["compiled_used"])

    def test_native_disagreement_stops_publication(self):
        solver = FactorSearch(Descent(lambda *_: None), Router(None), Counter())
        with self.assertRaises(ValueError):
            solver.solve((((1,), (1,)),), (((1,), (2,)),))

    def test_input_order_and_carrier(self):
        solver = FactorSearch(Descent(factor), Router(None), Counter())
        with self.assertRaises(ValueError):
            solver.solve((((1,), (1,)),), (((2,), (1,)),))
        with self.assertRaises(ValueError):
            solver.solve((((1,), (1,)),) * 2, (((1,), (2,)),) * 2)

    def test_reconstruction_membership_and_protected_positions(self):
        grid = Binding((3, 4))
        rng = random.Random(17)
        for _ in range(80):
            before, after = (bytes(rng.randrange(4) for _ in grid.keys) for _ in range(2))
            table = transition(before, after, grid)
            self.assertEqual(surface(grid, before, table), after)
            self.assertIsNone(surface(grid, before, table + table[:1]))
        self.assertIsNone(surface(grid, bytes(12), (((0, 2, 0), (-1, 2)),)))

    def test_router_explores_reproducibly_and_responds(self):
        def trace(seed):
            router = Router(seed)
            result = []
            for _ in range(80):
                choice = router.choose("example", [0, 1, 2])
                result.append(choice)
                router.pay("example", choice, 1 if choice == 2 else -1, 1)
            return result
        self.assertEqual(trace(9), trace(9))
        self.assertEqual(set(trace(9)), {0, 1, 2})
        self.assertGreater(trace(9).count(2), 60)


class OnlineTests(unittest.TestCase):
    def make(self, **options):
        return Kernel((100,), position(0), factor, **options)

    def test_generation_has_distinct_predecessors_and_use(self):
        on, off = self.make(), self.make(recursive=False)
        for place in (1, 3, 6, 10, 15, 21, 28):
            actual = position(place)
            positive, negative = on.ask(COMMAND), off.ask(COMMAND)
            on.pay(positive, actual)
            off.pay(negative, actual)
        self.assertEqual(positive.answer, actual)
        self.assertNotEqual(negative.answer, actual)
        program = positive.offers[positive.selected].program
        self.assertGreaterEqual(len(program.rules), 2)
        self.assertLess(max(program.origins), positive.event)
        self.assertEqual(len(program.origins), len(set(program.origins)))

    def test_coverage_credit_revocation_and_new_payment(self):
        kernel = self.make()
        for place in (1, 2, 3, 4, 12, 13, 14, 15):
            ticket = kernel.ask(COMMAND)
            kernel.pay(ticket, position(place))
        self.assertGreater(kernel.meter["withdrawn"], 0)
        self.assertGreater(kernel.meter["rebuilt_hit"], 0)
        self.assertEqual(ticket.answer, position(15))

    def test_changed_cardinality(self):
        kernel = Kernel((8,), bytes(8), factor)
        for place in range(1, 7):
            ticket = kernel.ask(COMMAND)
            actual = bytes([1]*place + [0]*(8-place))
            kernel.pay(ticket, actual)
        self.assertEqual(ticket.answer, actual)
        self.assertIsNotNone(ticket.selected)

    def test_repeat_parameter_successors(self):
        model, removed = self.make(), self.make(rebind=False)
        for index in (1, 3, 4, 6, 7, 9, 10, 12, 13, 15, 16, 18, 19, 21):
            left, right = model.ask(COMMAND), removed.ask(COMMAND)
            model.pay(left, position(index))
            removed.pay(right, position(index))
        self.assertEqual(left.answer, position(21))
        self.assertNotEqual(right.answer, position(21))
        chosen = left.offers[left.selected].program
        self.assertEqual(chosen.producer, "rebind")
        self.assertLess(max(chosen.origins), left.event)
        self.assertTrue(model.meter["paid/rebind"])
        self.assertTrue(model.meter["competing"])

    def test_objective_failure_partitions(self):
        ticket = Ticket(1, COMMAND, bytes(3), tuple(Offer((), None, value) for value in
                        (bytes([1,0,0]), bytes([0,1,0]))), None, None)
        for target, cause in [([1,0,0], "selection"), ([1,1,0], "joint"),
                              ([0,0,1], "uncovered"), ([1,1,1], "both")]:
            failure = obligation(ticket, bytes(target), ())
            self.assertEqual(failure["cause"], cause)
        self.assertEqual(len(failure["intersection"]), 2)
        self.assertEqual(failure["missing"], 1)

    def test_disjoint_goals_and_earned_depth(self):
        split = self.make()
        mixed = self.make(coupled=True, require_use=False)
        for place in (1, 3, 4, 8, 10, 11, 13, 17, 19, 26, 32, 35, 38, 40):
            for model in (split, mixed):
                payment = model.pay(model.ask(COMMAND), position(place))
                if model is split:
                    for purpose, options, *_ in payment["routes"]:
                        if purpose == "advance":
                            goals = {"program" if name in ("lift", "rebind") else "proof"
                                     for name in options}
                            self.assertEqual(len(goals), 1)
        self.assertGreater(split.meter["unpaid_teacher"], 0)
        self.assertGreater(split.meter["advanced/lift"], 0)

    def test_only_observed_single_valued_successors(self):
        kernel = self.make()
        for place in (1, 3, 4, 6, 7, 10, 11, 13, 14, 17, 18, 20, 21, 24, 25):
            ticket = kernel.ask(COMMAND)
            for offer in ticket.offers:
                if offer.program.producer == "rebind":
                    known = kernel.successors[offer.scope, offer.program.rules[0]]
                    self.assertEqual(len(known), 1)
                    self.assertIn(offer.program.generate(), known)
            kernel.pay(ticket, position(place))
        self.assertGreater(kernel.meter["ambiguous_successor"], 0)

    def test_delayed_competition_changes_actual_calls(self):
        router = Router(None)
        agenda = Agenda(router, Counter())
        done = []
        for _ in range(60):
            for role in ("left", "right"):
                agenda.offer(role, lambda name=role: done.append(name))
            selected = agenda.advance()
            self.assertEqual(selected, done[-1])
            self.assertIsNone(agenda.advance())
            agenda.pay(selected, 1 if selected == "right" else -1, 1)
        self.assertEqual(len(done), 60)
        self.assertGreater(done.count("right"), 45)
        self.assertEqual(done[0], "left")

    def test_signed_command_is_durable_before_settlement(self):
        gate = type("Gate", (), dict(factor=staticmethod(factor)))()
        with TemporaryFile() as stream:
            live = Session(gate, stream, live=True)
            live.start((1, 100), position(0))
            live.issue((6, 12, 18), (1, 100), position(0))
            stream.seek(0)
            row = json.loads(stream.read())
            self.assertEqual(row["record"]["command"], [6, 12, 18])
            self.assertNotIn("outcome", row["record"])
            with self.assertRaises(ValueError):
                live.report()
            live.settle((6, 12, 18), True, (1, 100), (position(1),))
            self.assertTrue(live.report()["prospective"])
            self.assertFalse(live.report()["authority"])

    def test_restoration_and_repeat_not_independent(self):
        kernel = self.make()
        for fresh in (True, False):
            ticket = kernel.ask(COMMAND)
            outcome = kernel.pay(ticket, position(0), windows=(position(3), position(0)))
            self.assertEqual(outcome["novel"], fresh)
        self.assertEqual(kernel.meter["endpoint_edits"], 0)
        self.assertEqual(kernel.meter["window_edits"], 8)

    def test_forged_repeated_and_crossed(self):
        kernel = self.make()
        ticket = kernel.ask(COMMAND)
        with self.assertRaises(ValueError):
            kernel.ask(COMMAND)
        with self.assertRaises(ValueError):
            kernel.pay(replace(ticket), position(0))
        with self.assertRaises(ValueError):
            kernel.pay(ticket, position(2), windows=(position(1),))
        kernel.pay(ticket, position(1))
        with self.assertRaises(ValueError):
            kernel.pay(ticket, position(1))

    def test_boundaries(self):
        kernel = self.make()
        for command in [(6, 0, 64), (6, -1, -1), (4, 3, 4), (True, -1, -1)]:
            with self.assertRaises(ValueError):
                kernel.ask(command)
        ticket = kernel.ask((7, -1, -1))
        self.assertFalse(ticket.offers)
        with self.assertRaises(ValueError):
            kernel.pay(ticket, position(0))
        self.assertEqual(kernel.pay(ticket, None)["status"], "boundary")
        with self.assertRaises(ValueError):
            kernel.ask(COMMAND)

    def test_review_and_stream_agree_across_boundaries(self):
        gate = type("Gate", (), dict(factor=staticmethod(factor)))()
        logs = [BytesIO(), BytesIO()]
        first, second = (Session(gate, log, live=False) for log in logs)
        def raw(place):
            return {"frame": [[list(position(place))]]}
        first.start((1, 100), position(0))
        second.audit((0, -1, -1), None, raw(0), False)
        for index in range(1, 12):
            command = (7, -1, -1) if index == 3 else COMMAND
            first.issue(command, (1, 100), position(index-1))
            with self.assertRaises(ValueError):
                first.settle((6, 2, 2), True, (1, 100), (position(index),))
            first.settle(command, index != 3, (1, 100), (position(index),))
            second.audit(command, raw(index-1), raw(index), index != 3)
        self.assertEqual(first.report(), second.report())
        counts = first.report()["counts"]
        self.assertEqual(counts["correct"] + counts["source_gained"] - counts["source_lost"],
                         counts["combined_correct"])
        for item in map(json.loads, logs[0].getvalue().splitlines()):
            if item["kind"] == "issue":
                self.assertEqual("recommendation" in item["record"], item["record"]["command"][0] != 7)
        self.assertEqual(first.report()["transcript"], sha256(logs[0].getvalue()).hexdigest())
        self.assertEqual([json.loads(row)["step"] for row in logs[0].getvalue().splitlines()
                          if json.loads(row)["kind"] == "review"], [5, 10])


if __name__ == "__main__":
    unittest.main()
