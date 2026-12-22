import unittest

from scripts.v21_scope_rotation import service_order


class PublicServiceRotation(unittest.TestCase):
    def test_interleave_before_repeating_without_granting_service(self):
        def make(name, action, **kwargs):
            return dict(comparison_scope=name, source="relation", action=dict(id=action, **kwargs),
                        reason="test_delayed_effect", unit="observation")

        rows = [make("a", 2), make("g", 1), make("c", 1), make("g", 1), make("b", 6, x=2, y=2),
                make("e", 6, x=1, y=2), make("d", 1), make("d", 2)]
        self.assertEqual(service_order(rows, {}), list("abcdeg"))
        v = dict(scope_rotation_version=1)
        self.assertEqual(service_order(rows, v), list("cdaebg"))
        self.assertEqual(service_order(reversed(rows), v), list("cdaebg"))
        self.assertEqual(service_order([rows[0]], v), ["a"])
        self.assertEqual(service_order([], v), [])
        self.assertEqual(service_order([make("a", 3), make("b", 3)], v), ["a", "b"])
        for wrong in (2, 1.0, "1", True, None):
            with self.assertRaises(ValueError):
                service_order(rows, dict(scope_rotation_version=wrong))
