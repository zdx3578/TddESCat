"""Whole-row comparisons for frozen circuit queries, including missing answers."""
from unittest import TestCase
from unittest.mock import patch

from tests.bench.v22_circuit_grouping import collect, compare, perturb_actions


class CircuitGrouping(TestCase):
    def test_permute_just_one_action_column(self):
        prefix = [1, 2, None, 0]
        self.assertEqual(perturb_actions([4, 1, 5], [1, 5, 4], prefix, 1),
                         [[1, 2, None, 0, None], [2, 2, None, 0, None], [0, 2, None, 0, None]])
        self.assertEqual(prefix, [1, 2, None, 0])
        for domain, menu in (([4, 1, 5], [5, 4]), ([4, 1, 1], [4, 1]), ([4, 1], [True, 4]),
                             ([4, 1], [1, 1]), ([4, 1], [1]), ([4, 1], [4, 1, 7])):
            with self.subTest(domain=domain, menu=menu), self.assertRaises(ValueError):
                perturb_actions(domain, menu, prefix, 1)

    def test_reject_disappearing_and_changed_fields(self):
        self.assertEqual(compare({"r": 1, "u": [0.]}, {"r": True, "u": [1e-22]}), ["r", "u"])
        with self.assertRaises(ValueError):
            compare({"r": 1}, {"r": 1, "u": []})

    def test_independent_check_compares_issued_row_and_every_field(self):
        def forecast(i):
            return dict(status="supported", probabilities=[0.125, 0.875], projections=[i], update=i)

        def rows(req):
            batch = []
            for i, cols in zip(req["evidence"], req["random_evidence"], strict=True):
                self.assertEqual(cols, [i])
                row = forecast(i)
                if len(req["evidence"]) == 1 and i == 1:
                    row["probabilities"][0] += 2**-54
                    row["update"] = 0
                if not req["projections"]:
                    del row["projections"]
                batch.append(row)
            return dict(status="supported", rows=batch)

        request = dict(evidence=[0, 1, 2], random_evidence=[[0], [1], [2]], projections=[[1]])
        with patch("tddesc_compute.posterior.query", side_effect=rows):
            result = collect(request, 0, dict(forecast(0), update=1))
        self.assertEqual(result["issued"], ["update"])
        self.assertEqual(result["max_probability_delta"], 2**-54)
        self.assertEqual(result["changed"], [
            dict(trial="single-1", position=1, fields=["probabilities", "update"]),
            dict(trial="unprojected-1", position=1, fields=["probabilities", "update"]),
        ])
        self.assertEqual(result["verified_rows"], 20)
        for bad in ([], [forecast(0)], [forecast(0), forecast(1), dict(status="unknown")]):
            with patch("tddesc_compute.posterior.query", return_value=dict(status="supported", rows=bad)):
                with self.assertRaisesRegex(ValueError, "Unanswered query group"):
                    collect(request, 0, forecast(0))
