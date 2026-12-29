from unittest import TestCase

from tests.bench.v22_cold_accounting import correction_evidence, phases


class SignedColdResults(TestCase):
    def test_another_member_of_the_corrected_reader_does_not_test_this_case(self):
        rejected = dict(reader="a", member=4, when=30, first=True, repaired="b", active_at=32)
        t = {("b", 7): [(33, "supported")], ("b", 4): [(34, "unknown"), (35, "refuted")]}
        report = correction_evidence([rejected], {"b": "correction"}, t)
        self.assertEqual(report["initial_refuted"], 1)
        self.assertEqual(report["first_refuted"], 1)
        self.assertEqual(report["programs"], 1)
        self.assertFalse(report["first_supported"])
        with self.assertRaises(ValueError):
            correction_evidence([rejected], {"b": "correction"}, {("b", 4): [(32, "supported")]})
        with self.assertRaises(ValueError):
            correction_evidence([rejected, rejected], {"b": "correction"}, t)

    def test_replays_do_not_add_up_as_new_outcomes(self):
        branches = {"live/settle": dict(ns=20, compile=6), "live/freeze": dict(ns=10, compile=2),
                    "common/clients": dict(ns=5, compile=1)}
        item = dict(cost=branches)
        total = phases({"one": item, "source": item})
        self.assertEqual(total["live"]["ns"], 30)
        self.assertEqual(total["common"]["ns"], 5)
