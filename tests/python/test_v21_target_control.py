"""Counterexamples and generic public pixel relations, independent of the benchmark games."""

from collections import Counter
from copy import deepcopy
from hashlib import sha256
from itertools import product
import os
from types import SimpleNamespace
import unittest

from tests.bench import v21_target_control_check as audit
from tests.bench import v21_target_control_freeze as seal
from tests.bench.v21_control_archive import Opportunity
from tests.bench.v21_control_protocol import Forecast, Receipt
from tests.bench.v21_target_control_dispatch import plan_for
from tests.bench.v21_target_control_grade import RealPreimages, SILENT, assemble, pair
from tests.bench.v21_target_control_query import Query, questions
from tests.bench.v21_target_control_terms import (
    Evidence, Goal, Ledger, difference_bits, minimal, objectives, project, relative_pair, support,
)


def point(width, x, color=7, background=2):
    data = bytearray([background]*(2*width))
    data[x] = color
    return bytes(data)


def public(pixels, step, cmd, rival, target=None):
    default = dict(status="unknown", edits=[], held=[], reads=[])
    forecasts = [dict(default, command=cmd), dict(default, command=rival)] if target else []
    return dict(menu=[1, 2, 6], stream=1, step=step, game="unknown", action=cmd, baseline=rival,
                extent=[2, len(pixels)//2], before=pixels.hex(), image=sha256(pixels).hexdigest(),
                first=0, segment=0, prefix=str(step), target=target or [], commands=[cmd, rival] if target else [cmd],
                local=dict(selected=cmd if target else None, forecasts=forecasts))


def fixture(width=6, i=1, y=0):
    first = public(point(width, y*width+i), 1, [6, i, y], [6, i, y])
    second = public(point(width, y*width+i+1), 2, [1, -1, -1], [2, -1, -1],
                    [[i+2, y, 2, 7], [i+1, y, 7, 2]])
    model = Ledger()
    questions(first, model)
    return first, second, model


class TargetGeneration(unittest.TestCase):
    def test_unoffered_coordinate_is_inferred_and_full_template_is_proved(self):
        for width, start, y in ((6, 1, 0), (12, 4, 1), (7, 0, 0)):
            _, current, model = fixture(width, start, y)
            terms = questions(current, model)
            self.assertTrue(terms["inside"])
            target, restore = terms["queries"]
            self.assertEqual(target["kind"], "fixed")
            self.assertEqual(target["target"], current["target"])
            self.assertEqual(len(target["extra"]), 1)
            self.assertEqual(target["extra"][0]["command"], (6, start+1, y))
            self.assertEqual(restore["kind"], "restore_exchange")
            self.assertEqual(restore["target"], [[start, y, 2, 7], [start+1, y, 7, 2]])

    def test_reading_is_name_invariant_and_respects_boundary(self):
        _, current, model = fixture()
        alternative = dict(current, game="no-opinion")
        self.assertEqual(questions(current, deepcopy(model))["queries"],
                         questions(alternative, deepcopy(model))["queries"])
        blank = questions(dict(current, segment=1), deepcopy(model))
        self.assertEqual(len(blank["queries"]), 1)
        self.assertFalse(blank["queries"][0]["extra"])
        current["action"] = [7, -1, -1]
        self.assertFalse(questions(current, model)["queries"])

    def test_retain_covered_original(self):
        _, current, model = fixture()
        current["local"]["forecasts"][0].update(status="write", edits=[[0, *e] for e in current["target"]])
        fixed = questions(current, model)["queries"][0]
        self.assertEqual(fixed["preferred"], tuple(current["action"]))
        self.assertFalse(fixed["extra"])

    def test_unobserved_neighbourhood_rejects_click(self):
        _, current, model = fixture()
        pixels = bytearray.fromhex(current["before"])
        pixels[2+6] = 7
        current["before"] = pixels.hex()
        self.assertFalse(questions(current, model)["queries"][0]["extra"])
        self.assertNotEqual(support(2, bytes(pixels), 6, 2), support(1, point(6, 1), 6, 2))

    def test_complete_exchange_can_rebind_both_colours(self):
        e = Evidence(1, (6, 1, 0), (6,), 7, 2, point(7, 1), point(7, 2))
        frame = point(7, 4, 8, 9)
        goal = Goal("fixed", {4: (8, 9), 5: (9, 8)})
        matches = list(relative_pair(e, goal, frame, Counter()))
        self.assertEqual(matches, [((3, 0), {2: 9, 7: 8}, {4: 9, 5: 8})])
        broken = bytearray(frame)
        broken[5] = 3
        self.assertFalse(list(relative_pair(e, goal, bytes(broken), Counter())))

    def test_counterexample_frontier_with_ties(self):
        a = Evidence(1, (6, 2, 0), (1, 2, 6), 6, 2, point(6, 2), point(6, 3))
        b = Evidence(2, a.command, a.menu, a.width, a.height, a.before, a.before)
        ledger = Ledger(examples=[a, b])
        ledger.by_command[a.command].extend([a, b])
        _, current, _ = fixture()
        query = Query(current, ledger)
        q = Goal("fixed", {2: (7, 2), 3: (2, 7)})
        counter = Counter()
        decision = query.forecast(a.command, [(a, (0, 0), {2: 2, 3: 7}, [], ())], q, counter)
        self.assertEqual(decision["conflicts"], [2])
        self.assertEqual(minimal([(7, a), (3, b)]), [b])
        self.assertEqual(minimal([(1, a), (2, b)]), [a, b])

    def test_no_partial_role_or_fabricated_content_identity(self):
        e = Evidence(1, (1, -1, -1), (1,), 3, 1, bytes([1, 2, 9]), bytes([2, 1, 9]))
        self.assertEqual([g.kind for g in objectives(e)], ["restore_exchange"])
        self.assertIsNone(project(e, (0, 0), bytes([1, 3, 9]), Goal("fixed", {0: (1, 2)})))
        e = Evidence(1, (1, -1, -1), (1,), 3, 1, bytes([1, 2, 2]), bytes([1, 2, 2]))
        self.assertFalse(objectives(e))

    def test_difference_keeps_only_changed_byte_positions(self):
        before = bytes([0, 0, 1, 15, 16, 255])
        after = bytes([128, 0, 1, 63, 23, 255])
        a, b = int.from_bytes(before, "little"), int.from_bytes(after, "little")
        mask = int.from_bytes(bytes([1]*6), "little")
        self.assertEqual(difference_bits(a, b, mask).to_bytes(6, "little"), bytes([1, 0, 0, 1, 1, 0]))


class PhysicalPair(unittest.TestCase):
    def setUp(self):
        header = dict(state="NOT_FINISHED", levels_completed=0, full_reset=False)
        self.first = Receipt(header, 1, 4, bytes([7, 2, 2, 2]))
        self.after = Receipt(header, 1, 4, bytes([2, 7, 2, 2]))
        self.a = (6, 0, 0)
        self.b = (1, -1, -1)
        self.issue = Opportunity("new", 3, 3, self.first, self.b, self.b, (self.b,), (), 0,
                                 0, 0, SILENT, self.first, None)
        self.target = ((0, 0, 7, 2), (1, 0, 2, 7))
        self.forecast = Forecast("write", frozenset(self.target), frozenset())

    def test_independent_comparator_must_reproduce(self):
        branches = [dict(command=list(cmd), original=False) for cmd in (self.a, self.b)]
        plan = dict(branches=branches)
        outcomes = {cmd: dict(receipt=self.after, status="ok") for cmd in (self.a, self.b)}
        measured, mismatch, costs = assemble(self.issue, plan, {}, outcomes)
        self.assertEqual(costs["fresh"], 2)
        self.assertEqual(mismatch, {self.b: "different_public_receipt"})
        self.assertIsNone(measured[self.b])
        with self.assertRaises(ValueError):
            assemble(self.issue, plan, {}, {self.a: outcomes[self.a]})
        branches[0]["original"] = True
        with self.assertRaises(ValueError):
            assemble(self.issue, plan, {}, outcomes)

    def test_whole_control_and_one_member_overlap(self):
        context = SimpleNamespace(target=self.target, before=self.first, baseline=self.b)
        proof = RealPreimages()
        cmp = {self.a: self.after, self.b: self.first}
        result = pair(context, cmp, self.a, self.forecast, SILENT, proof)
        self.assertEqual(result["answer"]["strict"], 1)
        self.assertEqual(result["answer"]["joint"], 1)
        self.assertEqual(result["answer"]["confirmed_unique"], 0)
        cmp[self.b] = Receipt(self.first.header, 1, 4, bytes([2, 2, 2, 2]))
        result = pair(context, cmp, self.a, self.forecast, SILENT, proof)
        self.assertEqual(result["answer"]["strict"], 0)
        self.assertEqual(result["first_rival"], 0)
        cmp[self.b] = None
        result = pair(context, cmp, self.a, self.forecast, SILENT, proof)
        self.assertEqual(result["status"], "boundary_or_missing")
        self.assertEqual(proof.proofs, 2)


class NativePredicates(unittest.TestCase):
    @unittest.skipUnless(os.getenv("V21_HISTORY_GAP") and os.getenv("V21_HISTORY_ROOTS"), "native GAP not set")
    def test_equalizer_and_rival_pullback(self):
        triples = [(d, x, y) for d in (0, 3, 255) for x, y in product((-1, d, d ^ 2), repeat=2)]
        matrix = seal.native_members(triples, os.environ["V21_HISTORY_GAP"], os.environ["V21_HISTORY_ROOTS"],
                                     batch_size=4)
        self.assertEqual(matrix["codes"], "012345678"*3)
        audit.verify_member_file(matrix)
        with self.assertRaises(ValueError):
            audit.verify_member_file(dict(matrix, codes="0"*len(triples)))

    def test_unobserved_is_not_explicit_denial(self):
        goal = {0: (2, 1), 1: (1, 2)}
        overlap = audit.ratings(goal, [1, 2], [None, 1])
        self.assertEqual(overlap["unique"], 1)
        self.assertEqual(overlap["rival_miss"], 1)
        with self.assertRaises(ValueError):
            audit.verify_group_file(dict(queries=[[2, 2, 0]], symbols="5"))

    def test_issued_plan_cannot_relabel_or_duplicate_an_archived_command(self):
        screen = Receipt(dict(available_actions=[1, 2, 6]), 2, 6, point(6, 2))
        frame = SimpleNamespace(chain="k")
        item = Opportunity("x", 1, 1, screen, (1, -1, -1), (2, -1, -1),
                           ((1, -1, -1), (2, -1, -1)), ((2, 0, 7, 2),), 0, 0, 0, None, screen, screen)
        new = dict(command=[6, 2, 0], roles=["fixed.active"], original=False)
        old = dict(command=[2, -1, -1], roles=["fixed.rival"], original=True)
        row = dict(game="x", step=1, prefix="k", branches=[old, new])
        calls = plan_for([row], [frame], [item])
        self.assertEqual(list(calls[0][2]), [(6, 2, 0)])
        self.assertNotIn((6, 2, 0), item.commands)
        for bad in ([new, new], [dict(new, original=True)], [dict(new, command=[6, 6, 0])],
                    [dict(old, original=False)], [dict(new, command=[7, -1, -1])]):
            with self.assertRaises(ValueError):
                plan_for([dict(row, branches=bad)], [frame], [item])
