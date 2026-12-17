import unittest
from scripts.v19_query_cost import GroupEvidence
from tests.bench.v19_count_sources import ActionSources, source_label


class CountAttribution(unittest.TestCase):
    def test_one_assessment_per_input_set_preserves_boundary_and_repetition(self):
        receipts = GroupEvidence()
        receipts.register_reset("start", "initial_reset")
        receipts.register_reset("again", "reset")
        receipts.register("a", "one")
        receipts.register("b", "one")
        sources = ActionSources(receipts, "two")
        for ref in ("a", "a", "b"):
            self.assertEqual(sources.compare(frozenset([ref]), {ref, "start"}),
                             ("unresolved", "disjoint_recorded_reads"))
        for ref in ("start", "again", "missing"):
            self.assertEqual(sources.compare(frozenset([ref]), {ref}), ("unresolved", "unresolved"))
        totals = sources.pressure()
        self.assertEqual(totals["source_requests"], 12)
        self.assertEqual(totals["source_classifications"], 7)
        self.assertEqual(totals["largest_event_set_multiplicity"], 2)
        self.assertEqual(totals["event_sets_by_status"], {"unresolved": 3, "disjoint_recorded_reads": 2})
        self.assertEqual(totals["group_sets_by_status"], {"unresolved": 3, "disjoint_recorded_reads": 1})
        with self.assertRaises(ValueError):
            sources.compare(frozenset(["a"]), {"b"})
        later = ActionSources(receipts, "one")
        self.assertEqual(later.compare(frozenset(["a"]), {"a"}), ("overlap", "overlap"))
        self.assertEqual(ActionSources(receipts, "two").pressure()["source_requests"], 0)

    def test_explain_every_input_once_even_when_it_has_multiple_consumers(self):
        origins = {"roles": {"a", "b"}, "outer": {"b", "c"}, "training": {"t"}}
        self.assertEqual(source_label(origins, {"b"}, "count"), "outer+roles")
        self.assertEqual(source_label(origins, {"a", "b", "t"}, "count"), "outer+roles+training")
        self.assertEqual(source_label(None, {"b"}, "translation"), "translation")
        with self.assertRaises(ValueError):
            source_label(origins, {"b", "z"}, "count")
