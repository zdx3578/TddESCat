"""Bounded alternatives and links between a failure and the very next trial."""
from unittest import TestCase

import numpy as np

from scripts.v22_generated_reads import Prefix
from scripts.v22_observation_order import conditions, refinement, usage, triggered
from scripts.v22_phase_availability import settle_availability
from tests.python.test_v22_phase_availability import B, CMD, history, payment, plan


def known(p, requests):
    issue = plan(p, requests)
    return issue["phase_availability"]["programs"][0], issue


class ObservationOrder(TestCase):
    def test_early_failure_splits_an_original_factor_and_links_to_later_payment(self):
        prefix, waiting = history()
        first, a = known(prefix, waiting)
        payment1 = payment("e2", "e3", B, [B, B, B])
        data = conditions(prefix, first)
        self.assertEqual(data["cuts"][0]["state"], "required")
        self.assertEqual(data["cuts"][0]["rebuild"]["effect"], "lost")
        self.assertEqual(data["cuts"][0]["witness"], "e1")
        order = refinement(prefix, first, True)
        self.assertTrue(order["broken"])
        self.assertEqual(order["collision"], ["e2", "later"])
        denied, requests = settle_availability(a, waiting, "e3", payment1)
        old = usage(prefix, first, waiting[0], payment1, denied["uses"][0])
        self.assertEqual(old["direct"], "e2")
        later = Prefix([*prefix.samples, payment1], np.array([B], dtype=np.uint8), CMD)
        second, b = known(later, requests)
        new = payment("e3", "e4", B, [B, [5, 6, 1], B])
        settlement, _ = settle_availability(b, requests, "e4", new)
        observed = usage(later, second, requests[0], new, settlement["uses"][0])
        revision = triggered(later, old, observed)
        self.assertTrue(revision["new_key"])
        self.assertTrue(revision["same_image"])
        self.assertEqual(revision["pair"], ["e2", "e3"])
        self.assertEqual(revision["difference"], [1, 3])
        self.assertEqual(revision["amount"], 2)
        self.assertEqual(revision["status"], "supported")
        self.assertRaises(ValueError, triggered, later, old, dict(observed, parent="foreign"))

    def test_a_duplicate_live_port_still_licenses_the_same_conclusion(self):
        prefix, waiting = history()
        first, _ = known(prefix, waiting)
        self.assertEqual(conditions(prefix, first)["cuts"][0]["state"], "required")
        first = prefix.samples[0]
        for sample in prefix.samples:
            sample.prior = np.append(sample.prior, sample.prior[2])
            sample.windows = [np.append(f, f[2]) for f in sample.windows]
        p = Prefix(prefix.samples, np.array([[*B, 1]], dtype=np.uint8), CMD)
        now, _ = known(p, waiting)
        cut = conditions(p, now)["cuts"][0]
        self.assertEqual(cut["state"], "alias")
        self.assertEqual(cut["rebuild"]["effect"], "same")
        self.assertEqual(cut["rebuild"]["selected"], [[0, 4, 1]])
        self.assertEqual(cut["replacement"], [[0, 4, 1]])
        # With the alias missing at the exact same issue, a support row
        # can no longer be used without retaining the original address.
        p = Prefix(prefix.samples, np.array([[*B, 0]], dtype=np.uint8), CMD)
        changed, _ = known(p, waiting)
        self.assertEqual(conditions(p, changed)["cuts"][0]["state"], "required")

    def test_unknowns_have_no_signed_output_projection(self):
        prefix, waiting = history(constant=True)
        unknown, _ = known(prefix, waiting)
        self.assertRaises(ValueError, conditions, prefix, unknown)
        prefix, waiting = history()
        first, _ = known(prefix, waiting)
        self.assertRaises(ValueError, conditions, prefix, dict(first, value=not first["value"]))
        self.assertRaises(ValueError, conditions, prefix, dict(first, witnesses=[[1, 2]]))
        self.assertRaises(ValueError, refinement, prefix, first, None)

    def test_disjoint_deletion_orders_keep_the_exact_family_before_a_new_case(self):
        from scripts.v22_observation_order import reductions
        a = reductions({0: {1, 2}, 1: {1, 3}, 2: {2, 4}, 3: {1, 2, 3}}, 4, [1, 2])
        self.assertEqual(a["clauses"], [[1, 2], [1, 3], [2, 4]])
        self.assertEqual(a["reversed"], [2, 3])
        self.assertEqual(a["substitutes"], {1: [2, 3], 2: [1, 4]})
        self.assertRaises(ValueError, reductions, {0: set()}, 3, [])
        self.assertRaises(ValueError, reductions, {0: {1, 2}}, 2, [2])

    def test_withhold_only_one_historical_answer_and_keep_lag_references(self):
        from scripts.v22_observation_order import WithoutLabel, masked
        prefix, waiting = history()
        first, a = known(prefix, waiting)
        refuting = payment("e2", "e3", B, [B, B, B])
        _, queued = settle_availability(a, waiting, "e3", refuting)
        later = Prefix([*prefix.samples, refuting], np.array([B], dtype=np.uint8), CMD)
        second, _ = known(later, queued)
        self.assertTrue(second["value"])
        cut = masked(later, second, "e3")
        self.assertEqual(cut["effect"], "reversed")
        self.assertFalse(cut["output"])
        self.assertEqual(cut["selected"], [[0, 3, 1]])
        self.assertRaises(ValueError, masked, later, second, "unpaid")
        self.assertEqual(masked(prefix, first, "e1")["status"], "no_contrast")
        view = WithoutLabel(later, 1)
        for port in ((0, 0), (0, 3), (1, 3), (2, 3), (1, -4)):
            col = later.column(port)
            self.assertEqual(view.column(port), [col[0], col[2], col[3]])
        self.assertEqual(view.ports(0, 1), later.ports(0, 2))
