from copy import deepcopy
import unittest

from scripts.v21_slot_probes import slot_probes, verify_slot_probes
from tests.bench.check_real_public import frozen_offer_ranking


def observation(unit, level):
    pixels = [[0]*16 for _ in range(10)]
    for i, row in enumerate(([0, 7, 7], [7, 7, 7], [0, 7, 7]), 1):
        pixels[i][1:4] = row
    pixels[2][9] = 5
    frame = [[v for v in r for _ in range(unit)] for r in pixels for _ in range(unit)]
    return dict(frame=[frame], available_actions=[6], state="NOT_FINISHED", game_id="g", guid="a",
                levels_completed=level)


class SlotProbe(unittest.TestCase):
    def test_rebind_and_suppression(self):
        proof = dict(id="p", status="hypothesis", game="g", refs=["a", "b", "c"], level=0,
                     action=dict(id=6, x=4, y=4), fields=[
                         dict(box=[10, 2, 11, 3], sources=[2], color=5, negative=[4]),
                         dict(box=[15, 2, 16, 3], sources=[1], color=3, negative=[3])])
        prior, live = observation(2, 0), observation(1, 1)
        sources = {"p": (proof, "local", prior)}
        rows = slot_probes(sources, live, [])
        self.assertEqual(list(rows), [(2, 2)])
        self.assertEqual(rows[2, 2][0]["scale"], (1, 2))
        self.assertFalse(slot_probes(sources, prior, []))
        self.assertFalse(slot_probes(sources, live, [("d", (6, 2, 2), None, None)]))
        self.assertFalse(slot_probes({"p": (proof, "prior", prior)}, live, []))
        self.assertFalse(slot_probes(sources, dict(live, guid="other"), []))
        q = dict(action=dict(id=6, x=2, y=2), source="intervention", reason="probe_visible_object",
                 control=False, slot_probes=rows[2, 2])
        decision = dict(task_arbitration=dict(candidates=[q]), query_batch={})
        session = dict(slot_probe_version=1, frozen=False)
        verify_slot_probes(session, decision, sources, live, [])
        for edit in (lambda c: c.pop("slot_probes"), lambda c: c.update(control=True),
                     lambda c: c["slot_probes"][0].update(advance="e"),
                     lambda c: c["action"].update(x=3)):
            altered = deepcopy(decision)
            edit(altered["task_arbitration"]["candidates"][0])
            with self.assertRaises(ValueError):
                verify_slot_probes(session, altered, sources, live, [])

    def test_arbitration_and_removal(self):
        ordinary = dict(action={"id": 1}, source="base", reason="uncovered", question="a", control=False,
                        unit="public_coverage", comparison_scope="a", unvisited=True)
        probe = dict(action={"id": 6, "x": 2, "y": 2}, source="intervention", question="b", control=False,
                     reason="probe_visible_object", unit="observation", comparison_scope="b",
                     unvisited=False, slot_probes=[dict(origin="e")])
        ready = {"a", "b"}
        self.assertEqual(frozen_offer_ranking([ordinary, probe], ready, 0)[0], probe)
        self.assertEqual(frozen_offer_ranking([ordinary, probe], ready, 0, arbitration={"coverage_start": True})[0],
                         ordinary)
        self.assertEqual(frozen_offer_ranking([ordinary, probe], ready, 0,
                         arbitration={"history_continuations": ["a"]})[0], ordinary)
        del probe["slot_probes"]
        self.assertEqual(frozen_offer_ranking([ordinary, probe], ready, 0)[0], ordinary)
