import unittest

from tddesc_compute.solver_adapter import synthesize_guard


class GuardConflictTests(unittest.TestCase):
    def test_first_original_witness_and_validation_of_trailing_rows(self):
        samples=[dict(features=[True],expected=v) for v in (True,True,False)]
        request=dict(features=["x"],samples=samples)
        self.assertEqual(synthesize_guard(request),dict(
            status="no_solution",reason="ambiguous_observed_features",witness=dict(left=1,right=3)))
        samples.append(dict(features=[None],expected=False))
        with self.assertRaises(ValueError):
            synthesize_guard(request)
