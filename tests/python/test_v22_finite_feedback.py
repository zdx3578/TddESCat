from copy import deepcopy
import unittest

from scripts.v22_operational import digest
from tests.bench.v22_finite_feedback import expected, summarize, verify


def series():
    x, y, z, f = [1, 1, 1, 3], [1, 1, 4, 2], [4, 1, 4, 5], [4, 1, 1, 2]
    return [dict(at=i, event=f"e{i}", before=f"e{i-1}", rows=rows)
            for i, rows in enumerate([[x], [x, y, z], [x], [y, f], [z]], 1)]


class NotificationTrials(unittest.TestCase):
    def test_mute_only_one_form_of_evidence(self):
        trace = expected(series())
        one, two, later = trace["trials"]
        self.assertEqual([one["at"], two["at"], later["at"]], [2, 2, 4])
        self.assertNotEqual(one["muted"], two["muted"])
        self.assertEqual(one["later"][-1]["paid"]["open"], [4, 4])
        self.assertEqual(two["later"][-1]["paid"]["open"], [5, 5])
        self.assertEqual(one["later"][-1]["after"], trace["calls"][3]["after"])
        self.assertEqual(two["later"][-1]["after"], trace["calls"][4]["after"])
        result = summarize(trace)
        self.assertEqual(result["counts"], dict(trials=3, first_open=9, calls=4, reappeared=2, positions=7,
                                                settled=1, still_partial=1, no_reappearance=1,
                                                extra_relative=5, extra_joint=0))
        self.assertIsNone(result["details"][-1]["restored"])

    def test_no_missing_shapes_no_experiment(self):
        first = series()[0]
        trace = expected([first, dict(first, before="e1", event="e3", at=3)])
        self.assertEqual(summarize(trace), dict(counts=dict(calls=1, trials=0), details=[]))
        self.assertIsNone(trace["calls"][0]["paid"])
        self.assertTrue(all(trace["calls"][1]["paid"]["closed"]))
        with self.assertRaises(ValueError):
            expected([first, first])
        with self.assertRaises(ValueError):
            expected(series()[::-1])

    def test_repeated_shape_preserves_multiplicity_across_colours(self):
        stream = series()
        stream[1]["rows"].append([7, 7, 0, 6])
        trace = expected(stream)
        self.assertEqual(trace["trials"][0]["positions"], 8)
        self.assertEqual(trace["calls"][1]["paid"]["open"], [13, 13])
        self.assertEqual(summarize(trace)["counts"]["positions"], 7)

    def test_verify_real_bindings_and_intervention(self):
        rows = series()
        trace = expected(rows)
        header = dict(game="x", producer="v", inputs=digest(rows))
        source = dict(rows=rows, binding=header, target=5)
        native = dict(binding=header, results=[dict(at=row["at"], definition=row["after"])
                                               for row in trace["calls"]])
        feedback = dict(binding=header, **trace)
        reviewed = dict(**header, result=digest(native), target=5, prefixes="p")
        self.assertEqual(verify(source, native, feedback, reviewed)["counts"]["settled"], 1)
        for issue in ("header", "timing", "case", "outcome", "basis", "source", "prior"):
            raw, run, paid = deepcopy(source), deepcopy(feedback), deepcopy(native)
            if issue == "prior":
                paid["results"][1]["at"] -= 1
            if issue == "source":
                raw["rows"][0]["rows"][0][1] = 2
            if issue == "header":
                run["binding"]["game"] = "y"
            if issue == "timing":
                run["trials"][0]["later"][0]["at"] = 2
            if issue == "case":
                run["trials"].pop()
            if issue == "outcome":
                run["calls"][2]["paid"]["totals"][0] += 1
            if issue == "basis":
                run["trials"][1]["later"][0]["paid"]["sources"].pop()
            with self.subTest(issue=issue), self.assertRaises(ValueError):
                verify(raw, paid, run, reviewed)


if __name__ == "__main__":
    unittest.main()
