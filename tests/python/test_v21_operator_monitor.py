from copy import deepcopy
import unittest

from scripts.v14_public_validation import checked_window_request_feedback
from scripts.v21_operator_monitor import OperatorMonitorAudit, calibration, feedback, judge


def observations():
    rows = []
    old = dict(frame=[[[0]]])
    for i, value in enumerate([1, 1, 0, 0, 1]):
        current = dict(frame=[[[value]]])
        if i == 3:
            current["frame"].insert(0, [[1]])
        event = dict(event_id=str(i+1), before_ref=str(i))
        changed = (old["frame"][-1] != current["frame"][-1])
        prediction = dict(before=event["before_ref"], command=[6, i, i], status="forecast",
                          parts=[dict(kind="clock", writes=[1] if changed else [])])
        result = dict(status="supported", event=event["event_id"], changed=int(changed))
        if i == 4:
            result.update(status="boundary", changed=None)
        frozen = judge(rows, prediction)
        actual = feedback(frozen, result, old, current)
        yield (dict(operator_monitor_version=1, response_operator_version=9),
               dict(response_operator=prediction, operator_judgment=frozen),
               dict(response_operator=result, operator_judgment=actual), event, old, current, True)
        rows.append(actual)
        old = current


class OperatorMonitor(unittest.TestCase):
    def test_aligned_losses_cold_start_and_boundaries(self):
        monitor = OperatorMonitorAudit()
        trials = list(observations())
        for sample in trials:
            monitor.verify(*sample)
        records = [r[2]["operator_judgment"] for r in trials]
        self.assertIsNone(records[0]["history_loss"])
        self.assertIsNone(records[1]["conditioned_loss"])
        self.assertEqual(records[2]["conditioned_loss"], dict(numerator=0, denominator=1))
        self.assertEqual(records[2]["history_loss"], dict(numerator=1, denominator=4))
        self.assertFalse(records[3]["quiet"])
        self.assertIsNone(records[4]["changed"])
        self.assertFalse(monitor.rows)
        data = calibration(records)
        self.assertEqual((data["issued"], data["paired"], data["observed"]), (5, 2, 4))
        self.assertAlmostEqual(data["public_brier"], (1/4+4/9)/2)
        self.assertEqual(data["conditioned_brier"], 0)
        self.assertIsNone(calibration(records[:2])["conditioned_brier"])

    def test_reject_later_observation_relabel_and_ablation(self):
        trials = list(observations())
        for mutate in (
            lambda s: s[0].update(operator_monitor_version=True),
            lambda s: s[1].pop("operator_judgment"),
            lambda s: s[1]["operator_judgment"]["conditioned"].update(observations=2),
            lambda s: s[2]["operator_judgment"].update(quiet=False),
            lambda s: s[2]["operator_judgment"]["history_loss"].update(numerator=0),
        ):
            monitor = OperatorMonitorAudit()
            for sample in trials[:2]:
                monitor.verify(*sample)
            third = deepcopy(trials[2])
            mutate(third)
            with self.assertRaises(ValueError):
                monitor.verify(*third)

    def test_sealed_feedback_keeps_the_real_comparison(self):
        judgment = list(observations())[2][2]["operator_judgment"]
        outcome = dict(id="a", status="preserved", predicted=True, changed=True, source_outside=False)
        pair = dict(version=1, baseline=dict(action=[3, -1, -1]), selected=dict(action=[2, -1, -1]),
                    feedback=outcome, unissued_outcome=None)
        check = dict(operator_judgment=judgment, window_preservation_feedback=outcome, preservation_comparison=pair)
        proof = dict(window_request_feedback=dict(version=3, history=None, construction=None,
                                                  preservation=pair, operator=judgment))
        checked_window_request_feedback(check, proof)
        for mutate in (lambda p: p.clear(),
                       lambda p: p["window_request_feedback"]["operator"].update(quiet=1),
                       lambda p: p["window_request_feedback"]["preservation"].update(unissued_outcome="won"),
                       lambda p: p["window_request_feedback"]["preservation"]["feedback"].update(source_outside=True)):
            altered = deepcopy(proof)
            mutate(altered)
            with self.assertRaises(ValueError):
                checked_window_request_feedback(check, altered)
