import unittest
from tests.bench.v19_count_sources import source_label


class CountAttribution(unittest.TestCase):
    def test_explain_every_input_once_even_when_it_has_multiple_consumers(self):
        origins = {"roles": {"a", "b"}, "outer": {"b", "c"}, "training": {"t"}}
        self.assertEqual(source_label(origins, {"b"}, "count"), "outer+roles")
        self.assertEqual(source_label(origins, {"a", "b", "t"}, "count"), "outer+roles+training")
        self.assertEqual(source_label(None, {"b"}, "translation"), "translation")
        with self.assertRaises(ValueError):
            source_label(origins, {"b", "z"}, "count")
