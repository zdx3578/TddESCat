"""Synthetic checks for extending the menu without guessing unmeasured outcomes."""

from collections import Counter
from itertools import product
import os
from types import SimpleNamespace
import unittest

from tests.bench.v21_control_limits_bounds import (
    Evidence, Menus, bound_native, cost_floor, disposition, envelope, limits, read_branches,
)
from tests.bench.v21_control_protocol import Receipt


def state(data=(0, 0), moves=(1, 2, 3), level=0, status="NOT_FINISHED", reset=False):
    header = dict(available_actions=list(moves), levels_completed=level, state=status, full_reset=reset)
    return Receipt(header, 1, len(data), bytes(data))


def case(rival, trial, **params):
    pending = params.pop("untried", 0)
    active = [(1, -1, -1), (2, -1, -1), (3, -1, -1)]
    item = SimpleNamespace(before=state(), baseline=active[0], target=((0, 0, 0, 7), (1, 0, 0, 1)))
    evidence = Evidence()
    submitted = [rival, *trial]
    replies = {k: dict(status="ok" if v else "missing", receipt=v) for k, v in zip(active, submitted)}
    branch = read_branches(item, replies, dict.fromkeys(active, ["original"]), evidence)
    coverage = dict(untried_click=pending, untried_simple=0, **params)
    return envelope(item, branch, coverage, evidence)


class PublicDomain(unittest.TestCase):
    def test_parameter_enumeration_and_isolation(self):
        try:
            menus = Menus()
        except ModuleNotFoundError as err:
            if err.name != "arcengine":
                raise
            self.skipTest("shared native SDK absent")
        frame = Receipt(dict(available_actions=[1, 5, 6, 7]), 64, 64, bytes(4096))
        points = [(6, x, y) for x in range(64) for y in range(64)]
        full = [(1, -1, -1), (5, -1, -1), *points]
        self.assertEqual(menus.coverage(frame, full),
                         dict(allowed=4098, ordinary=2, points=4096, tested=4098,
                              untried_click=0, untried_simple=0, isolated=1))
        partial = menus.coverage(frame, full[1:-1])
        self.assertEqual((partial["untried_simple"], partial["untried_click"]), (1, 1))
        for wrong in [[(7, -1, -1)], [(6, 0, 64)], [(2, -1, -1)], [full[0]]*2]:
            with self.assertRaises(ValueError):
                menus.coverage(frame, wrong)
        with self.assertRaises(ValueError):
            menus.coverage(state(moves=(6,)), [])

    def test_invalid_observations_separated(self):
        before = state()
        c = (2, -1, -1)
        self.assertEqual(disposition(before, c, None), "missing")
        self.assertEqual(disposition(before, c, state(level=1)), "level")
        self.assertEqual(disposition(before, c, state(status="GAME_OVER")), "terminal")
        self.assertEqual(disposition(before, c, state(reset=True)), "reset")
        self.assertEqual(disposition(before, (7, -1, -1), before), "isolated")
        self.assertEqual(disposition(before, c, state(data=(0,))), "shape")

    def test_no_mix_between_commands(self):
        measures = case(state(), [state((7, 2)), state((2, 1))])
        self.assertEqual(measures["missing_members"], [])
        self.assertEqual(measures["counts"]["exhausted_no_common_command"], 1)
        self.assertEqual(measures["code"], 0)
        self.assertEqual(case(state(), [state((7, 1))])["code"], 7)

    def test_rival_on_a_single_target_blocks_even_untried_candidates(self):
        view = case(state((7, 2)), [state((7, 1)), None], untried=1)
        self.assertTrue(view["hits"])
        self.assertEqual((view["verdict"], view["code"]), ("blocked", 0))

    def test_untried_missing_and_boundary_are_not_proof_of_impossibility(self):
        for obs, untried, code in [(state(), 1, 6), (None, 0, 6), (state(level=1), 0, 4)]:
            view = case(state(), [obs], untried=untried)
            self.assertEqual((view["verdict"], view["code"]), ("unknown", code))
        self.assertEqual(case(state(), [state()])["counts"]["exhausted_missing_site"], 1)

    def test_cost_order_and_ceiling(self):
        costs = [Counter(sessions=10, prefix_receipts=10), Counter(sessions=3, prefix_receipts=50)]
        report = cost_floor(dict(groups=11, lower=8, optimistic=10), costs, 90)
        self.assertEqual((report["need"], report["shortfall"], report["to_disprove"]), (10, 2, 1))
        self.assertEqual(report["minimum_costs"], dict(sessions=3, prefix_receipts=10))
        self.assertEqual(report["shortest_by_receipts"], costs[0])
        self.assertTrue(cost_floor(dict(groups=11, lower=8, optimistic=10), costs, 95)["impossible"])

    @unittest.skipUnless(os.getenv("V21_HISTORY_GAP"), "requires native CAP")
    def test_native_truth_table(self):
        atoms = list(product(range(2), repeat=5))
        response = bound_native(atoms, os.environ["V21_HISTORY_GAP"], os.environ["V21_HISTORY_ROOTS"])
        self.assertEqual(response["codes"], "".join(str(limits(a)) for a in atoms))
        self.assertEqual(set(response["codes"]), set("0467"))


class IndependentBindings(unittest.TestCase):
    def test_reject_swapped_reference_and_bad_multiplicity(self):
        from tests.bench.v21_control_limits_check import measured
        row = dict(target=[[0, 0, 1, 3]], baseline=[2, -1, -1],
                   commands=[dict(command=[1, -1, -1], status="continuous", readings=[0], hits=[0]),
                             dict(command=[2, -1, -1], status="continuous", readings=[1], hits=[])])
        data = dict(inputs=[[3, 3, 2], [3, 2, 2], [3, 1, 1]], codes="588")
        counts = Counter()
        measured(row, data, counts)
        self.assertEqual(counts, {0: 1, 1: 1})
        for readings in ([2], [1, 1], [-1], []):
            row["commands"][1]["readings"] = readings
            with self.assertRaises(ValueError):
                measured(row, data, Counter())
