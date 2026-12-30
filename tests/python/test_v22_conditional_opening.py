"""The new SDK supplies no outcome when compiling the scope, prefix or price."""
from copy import deepcopy
from itertools import product
from types import SimpleNamespace
import unittest

import numpy as np

from tests.bench.v22_conditional_opening import (
    basis, cycle, next_menu, payments, gate, proposal, adjacency, qualification,
)


def frame(value):
    return [[value, 3], [1, 1]]


def task():
    return dict(kind="prepare", program="a", goals=[[0, 0, 5]], holds=[[1, 0, 3]],
                consumer=[2, -1, -1], output=[[0, 0, 9]])


def paid(event, cmd, initial, *values):
    return SimpleNamespace(command=[cmd, -1, -1], event=event, prior=np.array(frame(initial)).ravel(),
                           windows=[np.array(frame(v)).ravel() for v in values])


class Opening(unittest.TestCase):
    def test_coverage_visits_ordered_pairs_and_does_not_read_game_id(self):
        c = basis(frame(1), [7, 1, 4, 2], 50)
        self.assertEqual(c, [[1, -1, -1], [2, -1, -1], [4, -1, -1]])
        cc = cycle(c)
        self.assertEqual(cc[:2], [c[-1], c[-1]])
        self.assertEqual(len(cc), 9)
        self.assertCountEqual(list(zip(cc, cc[1:]+cc[:1])), product(c, c))
        with self.assertRaises(ValueError):
            cycle([c[0], c[0]])
        self.assertEqual(cycle([c[0]]), [c[0]])

    def test_click_menu_freezes_distinct_complete_commands_until_the_menu_changes(self):
        a = next_menu(None, frame(1), [6, 7], 50)
        self.assertEqual(len(a["basis"]), 4)
        self.assertTrue(all(c[0] == 6 for c in a["basis"]))
        b = next_menu(a, frame(3), [7, 6], 50)
        self.assertEqual(a["basis"], b["basis"])
        self.assertEqual(b["index"], 1)
        c = next_menu(b, frame(3), [4], 50)
        self.assertEqual(c["commands"], [[4, -1, -1]])
        self.assertEqual(c["index"], 0)
        self.assertIsNone(next_menu(c, frame(3), [7], 50))

    def test_terminal_goal_cannot_be_an_already_achieved_or_held_color(self):
        e = dict(id="a", phase=0, prior=5, value=9, members=[[0, 0]], sources=["e1"])
        def candidate(v=1, holds=None):
            return proposal(np.array(frame(v)), [2, -1, -1], e, [[0, 0, 5]], [[1, 0, 3]], holds or [])
        self.assertEqual(candidate()["output"], task()["output"])
        self.assertIsNone(candidate(9))
        self.assertIsNone(candidate(1, [[0, 0, 1]]))
        self.assertIsNone(candidate(1, [[1, 0, 4]]))

    def test_probe_eligibility_requires_actual_whole_input_and_the_same_consumer(self):
        use = task()
        stage = dict(caller=use["consumer"], reason="eligible", applicability={"new": dict(status="natural")})
        checked = dict(goal=True, throughout=0, endpoint=0)
        self.assertTrue(gate(use, stage, checked, False))
        self.assertFalse(gate(use, stage, checked, True))
        self.assertFalse(gate(use, stage, dict(checked, goal=False), False))
        self.assertFalse(gate(use, stage, dict(checked, throughout=1), False))
        self.assertFalse(gate(use, dict(stage, reason="boundary"), checked, False))
        with self.assertRaises(ValueError):
            gate(use, dict(stage, caller=[1, -1, -1]), checked, False)
        stage["applicability"]["new"]["status"] = "missing"
        self.assertFalse(gate(use, stage, checked, False))

    def test_equal_cost_compares_bound_and_unbound_and_keeps_matching_origin(self):
        caller, neutral = [1, -1, -1], [2, -1, -1]
        self.assertEqual(payments(False, caller, neutral), dict(control=neutral, rebind=neutral, physical=caller))
        self.assertEqual(payments(True, caller, neutral), dict(control=neutral, rebind=caller, physical=caller))
        self.assertEqual(payments(False, None, None), dict(control=None, rebind=None, physical=None))
        with self.assertRaises(ValueError):
            payments(True, None, neutral)

    def test_adjacency_separates_completed_history_from_coincidental_references(self):
        rows = [paid("a", 1, 1, 5), paid("b", 2, 5, 9)]
        proof = adjacency(task(), rows, np.array(frame(1)), [1, -1, -1], ["a"], ["b"])
        self.assertEqual(proof, dict(same=[["a", "b"]], adverse=[]))
        self.assertFalse(adjacency(task(), rows, np.array(frame(1)), [1, -1, -1], [], ["b"])["same"])
        rows += [paid("c", 1, 1, 5), paid("d", 2, 5, 6)]
        self.assertEqual(adjacency(task(), rows, np.array(frame(1)), [1, -1, -1], ["a"], ["b"])["adverse"],
                         [["c", "d"]])
        changed = deepcopy(rows)
        changed[0].windows.insert(0, np.array([[1, 0], [1, 1]]).ravel())
        veto = adjacency(task(), changed, np.array(frame(1)), [1, -1, -1], ["a"], ["b"])
        self.assertFalse(veto["same"])
        self.assertIn(["a", "b"], veto["adverse"])

    def test_real_source_and_unequal_commands_and_groups_are_required(self):
        rows = [paid("a", 1, 1, 5), paid("b", 2, 5, 9)]
        roles = [(rows[0].command, ["a"]), (rows[1].command, ["b"])]
        self.assertTrue(qualification(rows, roles)["groups"])
        self.assertIsNone(qualification(rows, roles[:1]*2))
        self.assertIsNone(qualification(rows, [(rows[0].command, ["b"])]))
        self.assertIsNone(qualification(rows, [(rows[0].command, ["future"])]))

    def test_one_obligation_per_prefix_and_retention_of_unsolved_consumers(self):
        from scripts.v22_generated_reads import original
        from tests.bench.v22_conditional_opening import choose

        def screen(n):
            f = np.zeros(4096, dtype=np.uint8)
            f[0] = n
            return f

        def at(values):
            samples = [original(dict(event_id=f"e{i}", before_ref=f"e{i-1}"), [i, -1, -1], screen(a), [screen(b)])
                       for i, (a, b) in enumerate(zip(values, values[1:]), 1)]
            prior = dict(frame=[screen(values[-1]).reshape(64, 64).tolist()], available_actions=[1, 2, 3])
            return choose(samples, prior, [[i, -1, -1] for i in range(1, 4)], None, 4)

        none, _ = at([1])
        self.assertIsNone(none)
        passive, counts = at([1, 5, 9])
        self.assertEqual(passive["mode"], "passive")
        self.assertIsNone(passive["suggested"])
        self.assertEqual(counts["passive"], 1)
        active, counts = at([1, 5, 9, 1])
        self.assertEqual(active["mode"], "universal")
        self.assertEqual(active["adjacency"], dict(same=[["e1", "e2"]], adverse=[]))
        self.assertEqual(active["cuts"]["complete"], [None, None])
        self.assertEqual(counts["universal"], 1)
