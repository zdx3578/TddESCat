"""Pure proof algebra, without actions or simulated receipts."""

import unittest

from scripts.v14_effect_alternatives import ConfirmationGroups
from scripts.v21_control_paths import source_paths


class ControlProofs(unittest.TestCase):
    def setUp(self):
        self.groups = ConfirmationGroups(a="a", b="b", c="c", alias="g", test="g")

    def test_every_alias_must_be_covered_by_one_source_rule(self):
        left = dict(training=["a", "b", "start"], replication=dict(boundary="start", reads=["a", "b"]))
        right = dict(training=["b", "c", "start"], replication=dict(boundary="start", reads=["b", "c"]))
        self.assertEqual(source_paths(self.groups, "test", [left, right]),
                         {"replication": [["a", "b"], ["b", "c"]]})
        for incomplete in (dict(training=["b", "c"]),
                           dict(right, replication=dict(boundary="start", reads=["b"])),
                           dict(training=["alias", "b", "start"], replication=dict(boundary="start", reads=["alias", "b"])),
                           dict(training=["b", "missing", "start"], replication=dict(boundary="start", reads=["b", "missing"]))):
            self.assertEqual(source_paths(self.groups, "test", [left, incomplete]), {})

    def test_an_unknown_origin_is_not_a_new_group(self):
        self.assertEqual(source_paths(self.groups, "test", [dict(training=["a", "b"])]),
                         {"ordinary": [["a", "b"]]})
        for key in ("alias", "missing", "test"):
            self.assertEqual(source_paths(self.groups, "test", [dict(training=["a"]), dict(training=[key])]), {})
        with self.assertRaises(ValueError):
            source_paths(dict(self.groups), "test", [dict(training=["a"])])
        with self.assertRaises(ValueError):
            source_paths(self.groups, "test", [])
