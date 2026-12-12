"""Set and multiset arithmetic for independently checked numerical revisions."""

from itertools import product
import unittest

from scripts.v18_revision_readings import (
    count_readings, expression_category, numeric_columns, numeric_key, opposed_readings,
    port_members, query_disagreement, scalar_refutations, score_ablation,
)


class NumericRevisionTests(unittest.TestCase):
    def test_refuted_syntax_keeps_each_use_and_repeated_declaration(self):
        from scripts.v14_public_validation import semantic_digest

        expr = dict(code="1", ports=[], guard=[["k", 2]])
        claims = {i: dict(definition_version="v", semantic_digest="a", port=1, phase=-1, channel="k",
                          numeric_scope=i % 2, expression=expr) for i in range(5)}
        counts = scalar_refutations({0: {0: "refuted", 1: "refuted", 2: "refuted", 3: "unread", 4: "supported"}},
                                    claims, semantic_digest)
        self.assertEqual(len(counts), 1)
        self.assertEqual((counts[0]["queries"], counts[0]["uses"]), (3, 2))
        self.assertEqual(counts[0]["refs_sha256"], semantic_digest([0, 1, 2]))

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

    def test_numeric_columns_are_compacted_and_do_not_borrow_from_other_ports(self):
        columns = numeric_columns(dict(numeric=[[1, 2], [3]]), lambda x: x)
        self.assertEqual(port_members(columns, {1}, 1), {1, 2})
        self.assertEqual(port_members(columns, {2, 5}, 5), {3})
        self.assertIsNone(port_members(columns, {2}, 2))
        self.assertIsNone(port_members(columns, {1, 3}, 2))
        self.assertIsNone(port_members(None, {1}, 1))
        with self.assertRaises(ValueError):
            port_members(columns, {1, 2, 3}, 1)
        with self.assertRaises(ValueError):
            expression_category(3, port_members(columns, {1, 3}, 1), [{1, 2}])

    def test_all_comparable_parents_must_agree_on_original_membership(self):
        self.assertEqual(expression_category(1, {1, 2}, [{1}, {1, 3}]), "retained")
        self.assertEqual(expression_category(2, {1, 2}, [{1}, {1, 3}]), "added")
        for parents in ([], [None], [{1}, None], [{1}, {2}]):
            self.assertEqual(expression_category(1, {1, 2}, parents), "undetermined")
        self.assertEqual(expression_category(1, None, [{1}]), "undetermined")
        self.assertEqual(expression_category(None, {1}, [{1}]), "undetermined")

    def test_disagreement_matches_exhaustive_outcome_elimination(self):
        # Compare the optimized channel count with explicit sets of excluded
        # definitions for every possible answer, including an unseen one.
        domain = list(product((0, 1), (True, False, None), (0, 1)))
        for items in product(domain, repeat=3):
            statements = [dict(channel="k", definition=d, holds=h, value=x) for d, h, x in items]
            alternatives = [{(h, x) for d, h, x in items if d == key} for key in (0, 1)]
            unique = [next(iter(s)) for s in alternatives if len(s) == 1]
            worst = min(sum((x == outcome) != h for h, x in unique if h is not None)
                        for outcome in (0, 1, 2))
            score = query_disagreement(statements)
            self.assertEqual(score["separation"], worst)
            self.assertEqual(score["conflicting_definitions"], sum(len(s) > 1 for s in alternatives))

    def test_abstention_clashes_before_filter_and_read_counts_remain_disjoint(self):
        def claim(d, v, holds=True, c="k"):
            return dict(channel=c, definition=d, holds=holds, value=[v, 2])
        claims = {0: claim(0, 0), 1: claim(0, 0, None), 2: claim(1, 1),
                  3: claim(2, 0), 4: claim(2, 0), 5: claim(2, 2, c="other")}
        signed = {0, 2, 3, 4, 5}
        votes = {0: "supported", 1: "refuted", 2: "refuted", 3: "supported", 4: "unknown"}
        result = score_ablation(claims, signed, {0, 1, 2}, votes)
        full, revised, rest = (result[k] for k in ("full", "revision_only", "without_revision"))
        self.assertEqual([r["separation"] for r in (full, revised, rest)], [1, 0, 0])
        self.assertEqual(full["strongest_channels"], ["k"])
        self.assertEqual(full["conflicting_definitions"], 1)
        self.assertEqual(revised["opposing_pairs"], [dict(channel="k", supported=0, refuted=2)])
        self.assertEqual(rest["opposing_pairs"], [])
        self.assertEqual((full["supported"], full["refuted"], full["unread"]), (2, 1, 2))
        for field in ("declarations", "queries", "supported", "refuted", "unread"):
            self.assertEqual(full[field], revised[field] + rest[field])
