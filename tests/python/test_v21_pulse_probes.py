from copy import deepcopy
import unittest

from scripts.v21_pulse_probes import pulse_bounds, pulse_probes, verify_pulse_probes
from scripts.v21_response_operator import Screen, forecast
from scripts.v21_response_clocks import phase_changes


class PulseProbe(unittest.TestCase):
    def test_frozen_region_and_contacts(self):
        frame = [[0] * 14 for _ in range(12)]
        for x, y in [(4, 3), (7, 6)]:
            for i in range(2):
                frame[y+i][x:x+2] = [7, 7]
        frame[3][9] = 3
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
