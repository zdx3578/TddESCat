"""Set and multiset arithmetic for independently checked numerical revisions."""

from itertools import product
import unittest

from scripts.v18_revision_readings import count_readings, numeric_key, opposed_readings


class NumericRevisionTests(unittest.TestCase):
    def test_masks_do_not_promote_an_unread_query(self):
        for outcomes in product(("supported", "refuted", "unread"), repeat=3):
            values = dict(enumerate(outcomes))
            result = count_readings(values, {0, 1, 4}, {1, 2, 4})
            self.assertEqual(result["queries"], sum(result[k] for k in set(outcomes)))
            self.assertEqual(result["selected_queries"], [k for k in (0, 1) if outcomes[k] != "unread"])
            self.assertEqual(result["action_inputs"], [k for k in (1, 2) if outcomes[k] != "unread"])
        with self.assertRaises(ValueError):
            count_readings({1: "unresolved"}, set(), set())

    def test_only_opposite_signs_on_the_same_observable_form_a_witness(self):
        for channels in product(range(2), repeat=3):
            for values in product(("supported", "refuted", "unread"), repeat=3):
                pairs = opposed_readings(dict(enumerate(values)), dict(enumerate(channels)))
                eligible = {c for i, c in enumerate(channels) for j, d in enumerate(channels)
                            if c == d and values[i] == "supported" and values[j] == "refuted"}
                self.assertEqual(len(pairs), len(eligible))
                for pair in pairs:
                    self.assertIn(pair["channel"], eligible)
                    for status in ("supported", "refuted"):
                        self.assertEqual(values[pair[status]], status)
                        self.assertEqual(channels[pair[status]], pair["channel"])

    def test_product_key_includes_semantics_phase_and_port(self):
        keys = set()
        for version, semantic, port, phase in product(range(2), repeat=4):
            item = dict(definition_version=version, semantic_digest=semantic, port=port, phase=phase,
                        numeric_scope=True, window="final")
            keys.add(numeric_key(item))
            self.assertIsNone(numeric_key(dict(item, numeric_scope=None)))
            self.assertIsNone(numeric_key(dict(item, window="partial")))
        self.assertEqual(len(keys), 16)
