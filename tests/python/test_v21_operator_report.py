import unittest

from scripts.v21_operator_report import (
    command_label, discrete_effect, interventions, operator_summary, support_bounds,
)


def observation(command, view, verdict, kind="clock", change=1, visual="final_changed"):
    step = dict(view=view, command=command, status=verdict, pixels=dict(actual=change),
                experiments={}, opportunities=[], forecast="forecast",
                parts=[dict(kind=kind, predicted=change, status=verdict)])
    return dict(event=view, levels=1, previous_level=1, visual=visual, operator=step)


class OperatorReport(unittest.TestCase):
    def test_missing_and_conflict(self):
        self.assertIsNone(support_bounds({"empty": []})["interval"])
        result = support_bounds(dict(a=["supported"]*10, b=["refuted"], c=["unknown"]*8, d=[]))
        self.assertEqual(result["groups"], 3)
        self.assertEqual(result["interval"], [1/3, 2/3])
        clash = support_bounds(dict(a=["supported", "refuted"], b=["unknown"]))
        self.assertEqual(clash["verdicts"]["conflict"], 1)
        self.assertIsNone(clash["interval"])

    def test_visual_groups_do_not_imply_independence(self):
        act = command_label(dict(id=6, x=3, y=12))
        self.assertEqual(act, "ACTION6:3:12")
        measures = operator_summary([
            observation(act, "v", "supported"),
            observation(act, "v", "refuted"),
            observation("ACTION6:12:3", "v", "supported", kind="permutation", change=7),
            observation("ACTION3", "v1", "supported", kind="same_image", change=0),
            observation("ACTION7", "v2", "abstained", visual="isolated"),
            observation("ACTION3", "v3", "boundary", visual="level_boundary"),
        ])
        self.assertEqual(measures["supported_effects"], dict(strip_only=1, other_changes=1, no_final_change=1))
        self.assertEqual(measures["by_command"][act]["observed_views"]["verdicts"]["conflict"], 1)
        self.assertEqual(measures["by_command"]["ACTION3"]["observed_views"]["groups"], 1)
        self.assertIsNone(measures["by_command"]["ACTION7"]["observed_views"]["interval"])
        self.assertIsNone(measures["independent_sources"])
        self.assertIsNone(measures["high_confidence"])

    def test_change_keeps_unissued_unknown(self):
        old, new = dict(id=4), dict(id=6, x=5, y=9)
        change = dict(without=dict(action=old), changed_command=True)
        arb = dict(comparison=dict(slot_experiment=change), choice=dict(action=new))
        self.assertEqual(interventions(arb, new)["slot_experiment"],
                         dict(without="ACTION4", changed=True, unissued_effect=None))
        change["changed_command"] = False
        with self.assertRaises(ValueError):
            interventions(arb, new)

    def test_unassessed_pixels_are_not_errors_or_successes(self):
        p = dict(status="unseen", parts=[], sources=[])
        r = dict(status="abstained", parts=[], score=None, changed=21)
        self.assertEqual(discrete_effect(p, r)["pixels"], dict(actual=21, unassessed=21))
        r.update(status="boundary", changed=None)
        self.assertIsNone(discrete_effect(p, r)["pixels"])
        self.assertEqual(discrete_effect(None, None)["status"], "not_requested")
