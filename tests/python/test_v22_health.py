import unittest

import numpy as np

from scripts.v22_health import History, Monitor, checked_changes, forecast_metrics, grade, observe, rates


class TestStepHealth(unittest.TestCase):
    def test_unknown_layer_does_not_inherit_an_answer(self):
        truth = {(0, 0, 1, 2), (1, 0, 3, 4)}
        counts, observations, _ = forecast_metrics({"local": truth}, truth, final=None, pairs=[])
        self.assertEqual(rates(counts)["local_multi"]["rate"], 1)
        self.assertNotIn("final_multi", rates(counts))
        self.assertEqual({}, observations)
        self.assertIsNone(rates(counts)["objects"]["rate"])
        self.assertIsNone(rates(counts)["ordered_coverage"]["rate"])
        self.assertIsNone(rates(counts)["control_and_frame"]["rate"])

    def test_wrong_colour_not_counted_as_two_sites(self):
        truth = {(0, 0, 1, 2), (1, 0, 3, 4)}
        result = grade({(0, 0, 1, 3), (2, 0, 0, 1)}, truth)
        self.assertEqual([result[k] for k in ("omitted", "spurious", "wrong_value")], [1, 1, 1])
        for forecast, expected in ((set(), "silent"), (truth, "exact"), ({min(truth)}, "partial"),
                                   (truth | {(2, 0, 0, 1)}, "overwritten")):
            self.assertEqual(grade(forecast, truth)["result"], expected)

    def test_composition_can_destroy_an_exact_step(self):
        truth = {(0, 0, 1, 2), (1, 0, 3, 4)}
        for early, late, delta in ((truth, {min(truth)}, "loss"), ({min(truth)}, truth, "gain")):
            counts, signals, _ = forecast_metrics({"local": early, "final": late}, truth,
                                                  final="final", pairs=[("local", "final")])
            self.assertEqual(counts["local_to_final_multi_"+delta], 1)
            self.assertEqual(signals["final_multi"], delta == "gain")
            self.assertEqual("preserve_local_multi" in signals, delta == "loss")
            self.assertIsNone(rates(counts)["final_single"]["rate"])

    def test_nonempty_denominator_includes_silence(self):
        values = [{"final": set()}, {"final": {(0, 0, 1, 2)}}]
        first, *_ = forecast_metrics(values[0], values[1]["final"], final="final", pairs=[])
        second, *_ = forecast_metrics(values[1], set(), final="final", pairs=[])
        self.assertEqual(rates(first+second)["final_nonempty"]["rate"], 0)
        self.assertEqual(rates(first+second)["false_writes"]["rate"], 1)

    def test_phase_restoration_is_not_silence(self):
        prior = np.array([[1, 3]])
        truth, phases, restored = observe(prior, [np.array([[2, 4]]), prior])
        self.assertEqual((truth, list(map(len, phases)), restored), (set(), [2, 2], 2))
        for invalid in ([(0, 0, 1, 2)]*2, [(0, 0, 4, 2)], [(0, 0, 1, 1)]):
            with self.assertRaises(ValueError):
                checked_changes(invalid, prior)

    def test_immediate_warning_persist_and_recheck(self):
        history = History(5)
        for step, success in enumerate([True]*5+[False]+[True]*4+[True]*3+[False]*2, 1):
            current = history.update(step, success)
            if step == 6:
                self.assertEqual((current["event"], current["trend"]), ("first", "insufficient"))
        self.assertEqual(current["trend"], "worsening_twice")
        self.assertEqual(current["failures_latest_first"], [2, 1, 0])
        self.assertEqual((current["streak"], current["first_failure"]), (2, 14))
        self.assertEqual(history.update(21, True)["followup_of"], 14)
        with self.assertRaises(ValueError):
            history.update(21, True)

    def test_skipped_opportunity_does_not_clear_or_inflate(self):
        monitor = Monitor("audit", 5)
        def record(action, result, boundary="continuous"):
            return monitor.record(str(monitor.steps+1), [action, -1, -1], [1, 2, 7], boundary, {},
                                  {} if result is None else {"objects": result}, {})
        record(1, False)
        record(1, None)
        record(2, True)
        self.assertEqual(monitor.snapshot()["pending"], ["ACTION1/objects"])
        result = record(1, False)
        self.assertEqual(result["signals"]["ACTION1/objects"]["streak"], 2)
        self.assertTrue(record(7, None, "isolated")["censored"])
        self.assertEqual(record(1, True)["signals"]["objects"]["event"], "ok")
        self.assertEqual(monitor.snapshot()["by_action"]["7"]["counts"]["issued"], 1)


if __name__ == "__main__":
    unittest.main()

