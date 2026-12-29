"""Only a new local witness can restore an ablated generation authority."""
import unittest

from tests.bench.v22_source_reproof import Restoration, reconstruction
from tests.bench.v22_transfer_source_rule import PARENT


class RestorationTests(unittest.TestCase):
    def test_a_new_name_is_not_a_new_proof(self):
        recovery = Restoration("same")
        publication = dict(id="other", definition="same", support=["u", "v"])
        publication_args = dict(sequence=27, parent=None, generation=1, status="published")
        recovery.probe = object()
        recovery.at = 25
        with self.assertRaises(ValueError):
            recovery.track(27, "w", dict(uses=[], publications=[publication | publication_args]))
        with self.assertRaises(ValueError):
            recovery.track(27, "v", dict(uses=[], publications=[dict(publication, id=PARENT) | publication_args]))
        recovery.track(27, "v", dict(uses=[], publications=[publication | publication_args]))
        invoked = dict(method="other", status="supported", members=[1, 2], expected=3, actual=3)
        recovery.track(29, "new", dict(uses=[invoked], publications=[]))
        self.assertEqual(recovery.metrics["new_supported"], 2)
        with self.assertRaises(ValueError):
            recovery.track(30, "z", dict(uses=[dict(invoked, method=PARENT)], publications=[]))

    def test_unpaid_wrappers_do_not_count_as_different_results(self):
        a = dict(expected=5, actual=5, status="supported")
        b = dict(expected=4, actual=5, status="refuted")
        self.assertEqual(reconstruction(a, None), "absent")
        self.assertEqual(reconstruction(a, b), "changed")
        self.assertEqual(reconstruction(a, dict(a, method="other")), "same")
        with self.assertRaises(ValueError):
            reconstruction(a, dict(b, actual=6))
