from copy import deepcopy
import unittest

from scripts.v21_pulse_probes import pulse_bounds, pulse_probes, repaint_probes, verify_pulse_probes
from scripts.v21_response_operator import Screen, forecast
from scripts.v21_response_clocks import phase_changes, trace
from scripts.v21_slot_probes import slot_reopen


class PulseProbe(unittest.TestCase):
    def test_frozen_region_and_contacts(self):
        frame = [[0] * 14 for _ in range(12)]
        for x, y in [(4, 3), (7, 6)]:
            for i in range(2):
                frame[y+i][x:x+2] = [7, 7]
        frame[3][9] = 3
        frame[-1] = [12] * 14
        mid = deepcopy(frame)
        mid[1][2] = mid[9][11] = 2
        prior = dict(frame=[frame], available_actions=[6], state="NOT_FINISHED")
        response = dict(frame=[frame, mid, frame])
        screen = Screen(frame)
        screen.phases = phase_changes(prior, response)
        screen.pulse = pulse_bounds(prior, response)
        self.assertEqual(screen.pulse, (2, 1, 11, 9))
        rows = [(f"p{i}", (6, x, 1), Screen(frame), screen) for i, x in [(1, 1), (2, 0)]]
        probes = pulse_probes(rows)
        self.assertEqual(set(probes), {(4, 3), (7, 6)})
        self.assertIsNone(forecast(rows, "p2", screen, (6, 4, 3), version=4)["phase"])
        self.assertEqual(forecast(rows, "p2", screen, (6, 4, 3), version=3)["phase"]["scope"], "distinct_contacts")
        self.assertEqual(forecast(rows, "p2", screen, (6, 0, 4), version=4)["phase"]["scope"], "distinct_contacts")
        self.assertFalse(pulse_probes(rows[:1]))
        self.assertFalse(pulse_probes(rows[:1]*2))
        self.assertFalse(pulse_probes(rows + [("c", (6, 4, 3), Screen(frame), screen)]))
        offer = dict(source="intervention", reason="probe_visible_object", control=False,
                     action=dict(id=6, x=4, y=3), pulse_probe=probes[4, 3])
        decision = dict(task_arbitration=dict(candidates=[offer]), query_batch={})
        session = dict(response_operator_version=4, frozen=False)
        verify_pulse_probes(session, decision, prior, rows)
        for mutation in (lambda p: p.pop("pulse_probe"), lambda p: p.update(control=True),
                         lambda p: p["pulse_probe"]["peers"].pop(), lambda p: p["pulse_probe"].update(sources=[]),
                         lambda p: p["action"].update(x=0)):
            edited = deepcopy(decision)
            mutation(edited["task_arbitration"]["candidates"][0])
            with self.assertRaises(ValueError):
                verify_pulse_probes(session, edited, prior, rows)

        after = deepcopy(frame)
        after[3][4:6] = after[4][4:6] = [8, 8]
        after[-1][-2:] = [11, 11]
        current = Screen(after)
        current.ticks = trace(screen, current)
        rows.append(("p3", (6, 4, 3), screen, current))
        remaining = repaint_probes(rows)
        self.assertEqual(list(remaining), [(7, 6)])
        self.assertEqual(remaining[7, 6]["transform"], dict(color=8, sources=["p3"]))
        updated = dict(offer, action=dict(id=6, x=7, y=6), question="b", pulse_probe=remaining[7, 6])
        decision["task_arbitration"]["candidates"] = [updated]
        session.update(response_operator_version=20)
        verify_pulse_probes(session, decision, dict(prior, frame=[after]), rows)
        updated["pulse_probe"]["transform"]["sources"] = ["p2"]
        with self.assertRaises(ValueError):
            verify_pulse_probes(session, decision, dict(prior, frame=[after]), rows)
        updated["pulse_probe"]["transform"]["sources"] = ["p3"]
        prediction = forecast(rows, "p3", current, (6, 7, 6), version=20)
        self.assertEqual(prediction["status"], "forecast")
        self.assertEqual(prediction["scope"], ["p1", "p2", "p3"])
        self.assertEqual(prediction["sources"], [])
        self.assertEqual([p["kind"] for p in prediction["parts"]], ["recolor", "strip"])
        self.assertEqual(prediction["parts"][0]["writes"], [(x, y, 7, 8) for x in (7, 8) for y in (6, 7)])
        self.assertEqual(prediction["parts"][1]["writes"], [(10, 11, 12, 11), (11, 11, 12, 11)])
        self.assertEqual(forecast(rows, "p3", current, (6, 7, 6), version=19)["status"], "unseen")
        self.assertEqual(forecast(rows, "p3", current, (6, 8, 7), version=20)["status"], "unseen")
        ordinary = dict(source="intervention", reason="probe_visible_object", control=False, question="a")
        arb = dict(service_vote_version=1, action_comparison_version=1)
        self.assertEqual(slot_reopen(arb, [ordinary, updated], {"a"}, [], True, repaint=True), ["b"])
        for candidate in (dict(ordinary, control=True), dict(ordinary, slot_probes=[])):
            self.assertFalse(slot_reopen(arb, [candidate, updated], {"a"}, [], True, repaint=True))
        self.assertFalse(slot_reopen(arb, [ordinary, updated], {"a"}, ["a"], True, repaint=True))
        self.assertFalse(repaint_probes(rows + [("p4", (6, 7, 6), current, current)]))
        for x, y, ink in [(4, 3, 7), (0, 0, 2)]:
            wrong = deepcopy(after)
            wrong[y][x] = ink
            self.assertFalse(repaint_probes(rows[:2] + [("p3", (6, 4, 3), screen, Screen(wrong))]))
