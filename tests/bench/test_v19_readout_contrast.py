from collections import Counter
import unittest

from tests.bench import measurement_audit as meter
from tests.bench.v14_numeric_process import digest
from tests.bench.v19_readout_contrast import branch_difference, branch_key, count_domain, difference


class PaidReadoutComparison(unittest.TestCase):
    @staticmethod
    def scope(face_event, calibration, *, fill=1):
        box = (2, 4, 3, 1)
        bounds = dict(zip(("x", "y", "width", "height"), box))
        key = meter.identity(box, fill, 7, face_event, 0, True)
        template = [[0, 0, 3]]
        face = dict(box=bounds, fill=fill, rim=7, source=face_event)
        binding = dict(face=face, blank=0, from_end=True, calibrated_at=calibration)
        return dict(instance=digest(["discrete-component-count", template, [key]]), family="count",
                    unit="discrete-component", source=dict(include_displays=False, template=template,
                                                          exclusions=[binding], visibility=[]))

    def test_alignment_preserves_sources_and_frozen_geometry(self):
        a = count_domain(self.scope("reset1", "train1"), {"reset1": 0, "train1": 1})
        refs = {"reset2": 0, "train2": 1}
        b = self.scope("reset2", "train2")
        self.assertEqual(count_domain(b, refs), a)
        self.assertNotEqual(count_domain(b, dict(refs, train2=2)), a)
        self.assertNotEqual(count_domain(self.scope("reset2", "train2", fill=2), refs), a)
        with self.assertRaises(KeyError):
            count_domain(b, {"reset2": 0})
        with self.assertRaises(ValueError):
            count_domain(dict(b, instance="other"), refs)

    def test_duplicate_claims_do_not_hide_a_change_of_verdict(self):
        shared = ("same", "unknown")
        d = difference({shared, ("a", "supported")}, {shared, ("a", "refuted")})
        self.assertEqual(d, dict(shared={"unknown": 1}, lost={"supported": 1}, added={"refuted": 1}))

    def test_equal_values_preserve_branch_identity_multiplicity_and_event_reads(self):
        claim = dict(port=1, predicate="p", expression={"code": "0"}, definition_reads=["A"],
                     relation_reads=[], reads=["reset", "before"])
        indices = {"reset": 0, "before": 1}
        key = branch_key(claim, indices)
        self.assertEqual(key, branch_key(dict(claim, reads=["b", "a"]), {"a": 0, "b": 1}))
        for override in (dict(predicate="other"), dict(expression={"code": "4"}), dict(port=2),
                         dict(definition_reads=["B"]), dict(relation_reads=["r"]), dict(reads=["before"])):
            self.assertNotEqual(key, branch_key(dict(claim, **override), indices))
        with self.assertRaises(KeyError):
            branch_key(dict(claim, reads=["next"]), indices)
        view = ("same", "supported")
        delta = branch_difference(Counter({(view, key): 3}), Counter({(view, key): 1, (view, "other"): 1}))
        self.assertEqual(delta, dict(shared={"supported": 1}, lost={"supported": 2}, added={"supported": 1}))
