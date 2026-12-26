"""In-memory positive and negative protocol examples. No intervention receipts or SDK."""

from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace
import unittest

import numpy as np

from tests.bench.v21_competing_forecast import GuardedCommands
from tests.bench.v21_control_cap_inputs import stamp
from tests.bench.v21_control_cap_receipts import Sample
from tests.bench.v21_quotient_readback import Commands, exchanges
from tests.bench.v21_quotient_check import separators, validate
from tests.bench.v21_quotient_guard import Guard, witnesses
from tests.bench.v21_quotient_model import basis, control, route


class QuotientControl(unittest.TestCase):
    def setUp(self):
        self.first = [[8, 1, 2, 4, 5, 3, 6, 8]]
        self.exchange = [[1, 8, 4, 3, 5, 2, 6, 8]]
        self.complete = [[1, 4, 8, 3, 5, 2, 6, 8]]
        self.answer = [[1, 8, 4, 2, 5, 3, 6, 8]]
        row = dict(values=self.answer[0][:5], occupied=[2])
        tail = dict(kind="tail", keys=[2], occupied=[[3]], stable=dict(site=3, at=1))
        self.node = dict(kind="read", key=1, children=[dict(reading=row, next=tail)])
        self.model = dict(reference=sha256(bytes(self.first[0])).hexdigest(), extent=[1, 8],
                          question=dict(color=8, start=[1], targets=[3], refs=[dict(site=3, pixels=[[7, 0]])]),
                          bindings=[[1, -1, -1], [4, -1, -1]], members=[[[i, 0]] for i in range(5)],
                          selected=self.node)
        self.proof = dict(minimal=[[]], varied=[], classes=[1], factor=[1], labels=[1], required=[[1, 2, 3]])

    def apply(self, *frames, old=False):
        log = []
        guard = GuardedCommands(self.model) if old else Guard(
            self.model, {stamp(self.node): self.proof}, self.first, lambda **body: log.append(body))
        commands = []
        for i, command in enumerate(guard):
            commands.append(command)
            guard.observe(frames[i])
        return commands, log, guard.verdict if old else guard.finish

    def test_full_read_preserves_previous(self):
        current, log, result = self.apply([self.answer], [self.complete])
        prior, _, _ = self.apply([self.answer], [self.complete], old=True)
        self.assertEqual(current, prior)
        self.assertEqual(result, "completed")
        self.assertEqual([r["decision"] for r in log], ["matched", "trajectory"])

    def test_exchange_does_not_turn_a_miss_into_a_match(self):
        old, _, verdict = self.apply([self.exchange], old=True)
        current, log, outcome = self.apply([self.exchange], [self.complete])
        self.assertEqual(len(old), 1)
        self.assertEqual(verdict, "counterexample")
        self.assertEqual(current, self.model["bindings"])
        self.assertEqual(outcome, "completed")
        self.assertEqual(log[0]["decision"], "projected")
        self.assertEqual(log[0]["extensions"], [[(5, 0)]])

    def test_unique_evidence_required(self):
        for index, value in [(5, 3), (6, 8), (7, 6), (1, 3), (4, 6)]:
            frame = deepcopy(self.exchange)
            frame[0][index] = value
            with self.subTest(index=index):
                self.assertEqual(self.apply([frame])[-1], "read_stop")
        self.first[0][6] = 3
        self.model["reference"] = sha256(bytes(self.first[0])).hexdigest()
        self.exchange[0][6] = 2
        self.assertEqual(self.apply([self.exchange])[-1], "read_stop")

    def test_incompatible_support_or_varying_member(self):
        self.proof["required"][0].append(4)
        self.assertEqual(self.apply([self.exchange])[-1], "read_stop")
        self.proof["required"][0].pop()
        self.proof["varied"] = [4]
        self.assertEqual(self.apply([self.exchange])[-1], "read_stop")
        self.proof["varied"] = []
        self.proof["required"] = [None]
        self.assertEqual(self.apply([self.exchange])[-1], "read_stop")

    def test_abstain_and_frozen_signature(self):
        self.node["children"][0]["next"] = dict(kind="unresolved")
        self.proof["required"] = [None]
        self.assertEqual(self.apply([self.answer])[-1], "no_suffix")
        self.assertEqual(self.apply([self.exchange])[-1], "read_stop")
        self.proof["factor"] = [2]
        self.assertEqual(self.apply([self.answer])[-1], "read_stop")

    def test_multiple_windows_and_inventory_stop(self):
        self.assertEqual(self.apply([self.answer, self.exchange])[-1], "read_stop")
        self.assertEqual(self.apply([self.first, self.answer])[-1], "read_stop")
        self.node["children"][0]["next"].update(keys=[2, 1], occupied=[[3], [3]])
        for i, value in [(1, 5), (5, 7), (2, 4), (7, 1), (6, 8)]:
            frame = deepcopy(self.complete)
            frame[0][i] = value
            commands, log, verdict = self.apply([self.exchange], [frame, self.complete])
            self.assertEqual(len(commands), 2)
            self.assertEqual(log[-1]["decision"], "trajectory_stop")
            self.assertEqual(verdict, "trajectory_stop")

    def test_translation_support_and_ambiguity(self):
        before = np.array([[4, 4, 5, 1, 2, 2], [4, 9, 0, 0, 2, 8]])
        after = np.array([[4, 4, 5, 1, 7, 7], [4, 9, 0, 0, 7, 8]])
        shape = [[[1, 1], [2, 1], [1, 2]]]
        self.assertEqual(witnesses(shape, set(), before, after, [2], [7]),
                         [[(4, 0), (5, 0), (4, 1)]])
        self.assertIsNone(witnesses(shape, {(5, 0)}, before, after, [2], [7]))
        self.assertIsNone(witnesses(shape+shape, set(), before, after, [2, 2], [7, 7]))
        after[1, 4] = 2
        self.assertIsNone(witnesses(shape, set(), before, after, [2], [7]))

    def test_control_depends_on_hold_and_future_not_only_first_move(self):
        a = self.node["children"][0]["next"]
        self.assertNotEqual(control(a), control(dict(a, stable=None)))
        self.assertNotEqual(control(a), control(dict(a, keys=[2, 1])))
        self.assertNotEqual(control(a), control(dict(a, occupied=[[1]])))
        self.assertEqual(control(a), control(dict(a, steps=[{"values": [3]}])))

    def test_minimal_families_and_projection(self):
        rows = [dict(occupied=[5], values=list(v)) for v in ((1, 2, 1), (2, 2, 2), (2, 1, 1))]
        labels = [1, 2, 2]
        family, _, _ = basis(rows, labels)
        self.assertEqual(family, [[1], [2, 3]])
        self.assertEqual(family, separators(rows, [1, 2, 3], labels))
        rows[0]["occupied"] = [4]
        self.assertEqual(basis(rows, labels)[0], [[]])
        with self.assertRaises(ValueError):
            basis([rows[0], rows[0]], [1, 2])

    def test_all_unsplit_images_are_protected(self):
        ops = ((((1, 2), (2, 3)), ((3,), (1,))),)
        row = dict(occupied=[2], values=[5, 1, 4])
        nxt = dict(kind="tail", keys=[1], occupied=[[3]])
        self.assertEqual(route(ops, (1, 4, 5), 1, row, nxt, 1), [1, 2, 3])
        with self.assertRaises(ValueError):
            route(ops, (1, 4, 5), 1, row, dict(nxt, occupied=[[1]]), 1)

    def test_cartesian_square_factor_and_withdrawal(self):
        q = dict(readings=[1, 1, 2], controls=[2, 2, 1])
        proof = dict(left=[1, 2, 1, 2, 3], right=[1, 1, 2, 2, 3], equal=[1, 2, 3, 4, 5],
                     projection=[1, 1, 2], factor=[2, 1])
        validate(dict(q, id=stamp(q), result=proof))
        for field in proof:
            wrong = deepcopy(proof)
            wrong[field][0] += 1
            with self.assertRaises(ValueError):
                validate(dict(q, id=stamp(q), result=wrong))
        q["controls"] = [2, 1, 1]
        with self.assertRaises(ValueError):
            validate(dict(q, id=stamp(q), result=proof))
        validate(dict(q, id=stamp(q), result=dict(proof, equal=[1, 4, 5], factor=[])))

    def test_independent_physical_decision_record(self):
        def sample(frame, progress=0):
            return Sample({"levels_completed": progress}, (1, 1, 8), bytes(frame[0]))

        def forecast(pixels, pose):
            return dict(values=pixels[0][:5], occupied=pose, screen=sha256(bytes(pixels[0])).hexdigest(),
                        common=True, certain=False, side="known")

        self.node["prediction"] = forecast(self.answer, [2])
        tail = self.node["children"][0]["next"]
        tail["steps"] = [forecast([[1, 4, 8, 2, 5, 3, 6, 8]], [3])]
        journal = []
        initial = sample(self.first)
        observed = [sample(self.exchange), sample(self.complete, 1)]
        ledger = SimpleNamespace(last=initial, next=lambda k, v: journal.append((k, v)))
        cmd = Commands(dict(id="q", budget=2), self.model, {stamp(self.node): self.proof}, ledger)
        iterator = iter(cmd)
        self.assertEqual(next(iterator), self.model["bindings"][0])
        ledger.last = observed[0]
        self.assertEqual(next(iterator), self.model["bindings"][1])
        ledger.last = observed[1]
        status, rows, events = cmd.complete(dict(start=initial, replies=observed, stop="level"))
        self.assertEqual(len(journal), 1)
        self.assertEqual(journal[0], ("decision", events[0]))
        self.assertEqual(events[0]["decision"], "projected")
        self.assertEqual(events[0]["extensions"], [[[5, 0]]])
        self.assertEqual(rows[0]["guard"], "mismatch")
        self.assertEqual([r["member"] for r in rows], [1, 1])
        self.assertTrue(all(not r["screen"] and r["balanced"] for r in rows))
        self.assertTrue(status["hold"]["verified"] and status["goal"])
        self.assertEqual(status["progress"], 1)

    def test_row_major_exchange_rejects_wraparound(self):
        before, after = bytes([5, 5, 1, 1, 3, 3]), bytes([5, 5, 2, 2, 3, 3])
        self.assertEqual(exchanges([[0, 1]], set(), 3, before, after, [1], [2]), [])
        self.assertEqual(exchanges([[0, 1]], set(), 6, before, after, [1], [2]), [[2, 3]])
