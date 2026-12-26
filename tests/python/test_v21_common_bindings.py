"""Small synthetic inputs. Nothing here contributes a physical observation."""

from collections import Counter
from copy import deepcopy
import unittest

import numpy as np

from scripts.v21_common_bindings import (
    binding_scope, minimum, verify_shared_bindings, verify_shared_selection,
)
from tests.bench.v21_shared_controls import schedule
from tests.bench.v21_shared_grade import compare, plan_totals
from tests.bench.v21_shared_repeat import validate_correction


def fixture(center=False, scale=2):
    palette = [2, 4, 7, 5]
    step = scale+2
    button = sorted([[1, 2], [2, 1], [2, 2], [2, 3], [3, 2]])
    groups = [[[7+i*step, 3+j] for j in range(scale)] for i in range(4)]
    sites = [group[0] for group in groups]

    def frame(turn):
        board = np.zeros((6+scale, 9+step*4), dtype=np.uint8)
        for x, y in button:
            board[y, x] = 11
        for i, group in enumerate(groups):
            for x, y in group:
                board[y, x] = palette[(i-turn) % len(palette)]
        board[0, 6] = 2
        return board

    representative = [6, 2, 2]
    other = [6, 1, 2]
    selected = representative if center else other
    aliases = [other, representative if center else [6, 2, 3]]
    motion = [2, 3, 4, 1]
    history = {"a": (aliases[0], frame(0), frame(1)), "b": (aliases[1], frame(1), frame(2))}
    basis = dict(move=motion, cost=12*step**2, preference="unique", alternatives="1")
    proof = dict(method="callback", pairs=4, agreement=4, classes=4)
    claim = dict(command=selected, representative=representative, mode="representative" if center else "coordinate",
                 aliases=aliases, button=button, sources=["a", "b"], basis=basis, proof=proof)
    rule = dict(command=selected, condition=None, members=groups, sites=sites, sources=["a", "b"], counts=["1", "1"],
                blocks=[dict(sources=[i], targets=[j]) for i, j in enumerate(motion, 1)], **basis)
    board = frame(2)
    plan = dict(shared_bindings=[claim], rules=[rule], members=groups, sites=sites, bindings=[selected], moves=[motion],
                menu=[6], reference=board.ravel(order="F").tolist(), extent=list(board.shape), sources=["0", "a", "b"],
                question=dict(refs=[dict(site=1, pixels=[[6, 0]])]))
    return plan, history


def side(plan):
    claim, = plan["shared_bindings"]
    mode = claim["mode"] == "coordinate"
    control = dict(plan=plan, sources=plan["sources"], probe={"binding": claim}, command=claim["command"],
                   binding_review={"accepted": 1, "coordinates": int(mode)})
    option = dict(reason="retest_observed_coordinate" if mode else "probe_visible_object")
    return control, option


class SharedBindings(unittest.TestCase):
    def test_different_positions_and_scales(self):
        for scale in (2, 3, 5):
            for center in (False, True):
                plan, history = fixture(center, scale)
                verify_shared_bindings(plan, history)
                verify_shared_selection(*side(plan), history)

    def test_missing_alias_support(self):
        plan, history = fixture()
        claim = plan["shared_bindings"][0]
        claim["sources"] = ["a", "missing"]
        with self.assertRaisesRegex(ValueError, "incomplete click"):
            verify_shared_bindings(plan, history)

    def test_drop_declaration(self):
        plan, history = fixture()
        del plan["shared_bindings"]
        with self.assertRaisesRegex(ValueError, "undeclared alias"):
            verify_shared_bindings(plan, history)

    def test_unobserved_center_and_outside_click(self):
        plan, history = fixture()
        claim = plan["shared_bindings"][0]
        for cmd in ([6, 2, 2], [6, 1, 1], [6, 3, 2]):
            claim["command"] = cmd
            with self.assertRaisesRegex(ValueError, "missing measured"):
                binding_scope(claim, history["b"][2], history)

    def test_coordinate_does_not_borrow_center_authority(self):
        plan, history = fixture()
        control, option = side(plan)
        option["reason"] = "probe_visible_object"
        with self.assertRaisesRegex(ValueError, "coordinate purpose"):
            verify_shared_selection(control, option, history)
        with self.assertRaisesRegex(ValueError, "inconsistent candidate"):
            verify_shared_selection(dict(control, binding_review=dict(accepted=2, coordinates=1)),
                                    side(plan)[1], history)

    def test_trigger_counterexample_inside_projected_hole(self):
        plan, history = fixture()
        claim = plan["shared_bindings"][0]
        current = history["b"][2]
        history["c"] = ([6, 1, 1], current, current.copy())
        with self.assertRaisesRegex(ValueError, "counterexample"):
            binding_scope(claim, current, history, continued=True)

    def test_changed_trigger_and_discontinuity(self):
        plan, history = fixture()
        _, before, after = history["a"]
        before[2, 2] = 3
        with self.assertRaisesRegex(ValueError, "moving trigger"):
            verify_shared_bindings(plan, history)
        before[2, 2] = 11
        after[0, 0] = 3
        with self.assertRaisesRegex(ValueError, "boundary"):
            verify_shared_bindings(plan, history)

    def test_tie_and_wrong_price(self):
        groups = [[(0, 0)], [(2, 0)], [(1, 1)], [(1, 3)]]
        basis = dict(move=[3, 4, 1, 2], cost=24, alternatives="2", preference="minimum")
        with self.assertRaisesRegex(ValueError, "tied assignment"):
            minimum(groups, basis, [1, 1, 2, 3], [2, 3, 1, 1])
        plan, history = fixture()
        plan["shared_bindings"][0]["basis"]["cost"] += 1
        with self.assertRaisesRegex(ValueError, "displacement cost"):
            verify_shared_bindings(plan, history)

    def test_wrong_ambiguity_or_pullback(self):
        for field in ("agreement", "pairs", "classes"):
            plan, history = fixture()
            plan["shared_bindings"][0]["proof"][field] -= 1
            with self.assertRaisesRegex(ValueError, "compatibility"):
                verify_shared_bindings(plan, history)
        plan, history = fixture()
        plan["rules"][0]["counts"][0] = "4"
        with self.assertRaisesRegex(ValueError, "running ambiguity"):
            verify_shared_bindings(plan, history)

    def test_disagreeing_plan_or_reference(self):
        plan, history = fixture()
        rival = deepcopy(plan)
        rival["moves"] = [[4, 1, 2, 3]]
        with self.assertRaisesRegex(ValueError, "detached shared"):
            verify_shared_bindings(rival, history)
        plan["question"]["refs"][0]["pixels"] = [plan["sites"][0]]
        with self.assertRaisesRegex(ValueError, "moving reference"):
            verify_shared_bindings(plan, history)

    def test_control_labels_are_preserved_on_deduplication(self):
        history = [(dict(command=[1, -1, -1], menu=[1, 2], prefix=str(i)), None) for i in range(2)]
        command = [[1, -1, -1]]
        plans = {0: dict(exact=command, representative=command, observed=command*2), 1: dict(exact=command)}
        jobs = list(schedule("sample", history, plans))
        self.assertEqual(len(jobs), 3)
        self.assertEqual(jobs[0]["labels"], ["exact", "representative", "historical.1"])
        self.assertEqual(jobs[0]["skipped"], [{"width": 2, "reason": "tail"}])
        self.assertEqual(jobs[-1]["labels"], ["exact"])
        self.assertEqual(jobs[-1]["skipped"], [{"width": 1, "reason": "tail"}])

    def test_different_targets_are_never_paired_as_wins(self):
        old = dict(first=[6, 1, 2], session=3, members=4, progress=0, target=1)
        totals = Counter()
        compare(totals, old, dict(old, target=2, progress=1))
        self.assertEqual(totals["different_target"], 1)
        self.assertEqual(totals["new_only"], 0)
        self.assertEqual(totals["same_target"], 0)

    def test_early_terminal_and_unknown_screen(self):
        facts = dict(issued=1, progress=0, goal=True, stop="terminal", hold=dict(verified=False, planned=2))
        windows = [dict(phase="boundary_first", outside=0, member=0, occupied=True, known=False),
                   dict(phase="boundary_later")]
        totals = plan_totals(facts, 2, windows)
        self.assertEqual([totals[k] for k in ("full", "strict", "full_member", "verified_hold")], [0]*4)
        self.assertEqual(totals["hold_unissued"], 1)
        self.assertEqual(totals["boundary_later"], 1)
        self.assertEqual(totals["boundary_first_unknown"], 1)
        self.assertEqual(totals["boundary_first_screen"], 0)
        with self.assertRaisesRegex(ValueError, "missing scored window"):
            plan_totals(facts, 2, windows[1:])

    def test_parallel_cost_columns_require_same_value_and_frozen_input(self):
        before = dict(cost=dict(equalizers=10, native_ns=11, pullbacks=1), code={}, seal="A")
        after = dict(cost=dict(equalizers=5, expected_equalizers=5, native_ns=12, pullbacks=1), code={}, seal="A")
        validate_correction(before, after)
        for bad in (dict(after, seal="B"), dict(after, code={"other": "C"}),
                    dict(after, cost=dict(after["cost"], equalizers=4, expected_equalizers=6)),
                    dict(after, cost=dict(after["cost"], pullbacks=2))):
            with self.assertRaises(ValueError):
                validate_correction(before, bad)
