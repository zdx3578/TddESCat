"""Finite relations only. Compare the search against all functional keys."""

from itertools import combinations, product
from unittest import TestCase

from scripts.v14_public_validation import minimal_distinction_cover
from tests.bench.v18_decoder_search import choose_decoder


def search(rows, retained, residual):
    # These relations have a unique identifier as the first retained column.
    for i, row in enumerate(rows, 1):
        if any(row[c] != rows[0][c] for c in residual):
            differences = [j for j, c in enumerate(retained, 1) if row[c] != rows[0][c]]
            proof = minimal_distinction_cover([differences], [[1, i]])
            break
    else:
        proof = minimal_distinction_cover([], [])
    seed = [retained[i - 1] for i in proof["selected"]]
    return choose_decoder(rows, retained, residual, seed, proof)


class DecoderSearch(TestCase):
    def test_versioned_derivation_rebinds_deletion_witnesses_to_winning_order(self):
        from tests.bench.v14_program_process import derived_count_keys

        bits = [(0, 0), (1, 1), (0, 1), (1, 0)]
        rows = [(i, x, y, x | y) for i, (x, y) in enumerate(bits * 2)]
        legacy = derived_count_keys(rows, 4, [0], [1, 2])
        current = derived_count_keys(rows, 4, [0], [1, 2], search_decoders=True)
        self.assertNotIn("decoder_family", legacy)
        self.assertEqual((legacy["encoded"], current["encoded"]), (24, 16))
        from tests.bench.v18_query_costs import decoder_choice, decoder_work
        self.assertIsNone(decoder_choice(legacy))
        self.assertFalse(decoder_work(legacy, False))
        work = decoder_work(current, False)
        self.assertEqual((work["decoder_candidates"], work["decoder_collisions"]), (3, 2))
        self.assertEqual(work["decoder_selected_smaller"], 1)
        self.assertNotIn("decoder_adopted_smaller", work)
        selected = decoder_choice(current)
        self.assertEqual((selected["seed"]["cells"], selected["cells"]), (24, 16))
        self.assertEqual((selected["order"], selected["columns"]), ([1, 2, 0], [1, 2]))
        repeated = decoder_work(current, True)
        self.assertEqual((repeated["decoder_candidates"], repeated["decoder_collisions"]), (0, 0))
        self.assertEqual(repeated["decoder_reuses"], 1)
        self.assertEqual(current, derived_count_keys(rows[::-1], 4, [0], [1, 2], search_decoders=True))
        order = current["decoder_family"]["order"]
        key = [order[i-1] for i in current["decoder"]["selected"]]
        self.assertEqual(key, current["layout"]["determinant"])
        for row in current["decoder"]["deletion"]:
            a, b = [rows[i-1] for i in row["source"]]
            self.assertNotEqual(a[-1], b[-1])
            self.assertEqual([c for c in key if a[c] != b[c]], [order[row["column"]-1]])

    def test_smaller_dictionary_may_still_lose_to_the_full_relation(self):
        from tests.bench.v14_program_process import derived_count_keys
        from tests.bench.v18_query_costs import decoder_choice

        # The first two rows force a separate index on column 2.
        rows = [(0, 0, 0, 0), (0, 0, 1, 0), (1, 1, 0, 1), (2, 0, 0, 0), (3, 1, 0, 1)]
        current = derived_count_keys(rows, 4, [0], [1], search_decoders=True)
        choice = decoder_choice(current)
        self.assertEqual((choice["seed"]["cells"], choice["cells"]), (12, 6))
        self.assertEqual(current["status"], "not_smaller")
        self.assertFalse(choice["selected_smaller"])

    def test_multi_column_seed_is_not_retested(self):
        rows = [(0, 0, 0, 0), (0, 1, 1, 1), (1, 0, 1, 1), (1, 1, 0, 0)]
        proof = minimal_distinction_cover([[2, 3], [1, 3]], [[1, 2], [1, 3]])
        self.assertEqual(proof["selected"], [1, 2])
        winner, family = choose_decoder(rows, [0, 1, 2], [3], [0, 1], proof)
        self.assertEqual(winner, [2])
        self.assertEqual(family["seed"], dict(columns=[0, 1], entries=4, cells=16))
        self.assertEqual(family["trials"], [dict(columns=[2], collision=None, entries=2)])
        with self.assertRaisesRegex(ValueError, "unequal residuals"):
            choose_decoder(rows, [0, 1, 2], [3], [0], proof)

    def test_stale_candidates_are_removed_and_joint_key_is_discovered(self):
        bits = [(0, 0), (1, 1), (0, 1), (1, 0)]
        rows = [(i, x, y, x | y) for i, (x, y) in enumerate(bits * 2)]
        winner, family = search(rows, [0, 1, 2], [3])
        self.assertEqual(winner, [1, 2])
        self.assertEqual(family, dict(status="complete", order=[1, 2, 0],
                         seed=dict(columns=[0], entries=8, cells=24), trials=[
                             dict(columns=[1], collision=[1, 3], entries=None),
                             dict(columns=[2], collision=[1, 4], entries=None),
                             dict(columns=[1, 2], collision=None, entries=4)]))

    def test_collision_compares_the_first_row_of_a_group(self):
        rows = [(0, 0, 2, 0), (1, 1, 2, 1), (2, 0, 2, 0), (3, 0, 2, 1)]
        winner, family = search(rows, [0, 1], [2, 3])
        self.assertEqual(winner, [0])
        self.assertEqual(family["trials"], [dict(columns=[1], collision=[1, 4], entries=None)])
        self.assertEqual(family["seed"]["cells"], 16)

    def test_retained_positions_and_ties(self):
        rows = [(0, 0, 0, 0), (1, 1, 1, 1)]
        winner, family = search(rows, [2, 1, 0], [3])
        self.assertEqual(winner, [2])
        self.assertEqual([t["columns"] for t in family["trials"]], [[1], [0]])
        rows.extend([(1, 1, 2, 1), (1, 1, 3, 1)])
        winner, family = search(rows, [2, 1, 0], [3])
        self.assertEqual(winner, [1])
        self.assertEqual(family["order"], [1, 2, 0])

    def test_empty_key_and_budget_boundary(self):
        for width, n, status in ((6, 512, "complete"), (6, 513, "work_limit"), (7, 2, "work_limit")):
            rows = [(i,) + (1,) * width for i in range(n)]
            retained = list(range(width))
            winner, family = search(rows, retained, [width])
            self.assertEqual(winner, [])
            self.assertEqual(family, dict(status=status, order=retained, trials=[],
                                         seed=dict(columns=[], entries=1, cells=2)))
        rows = [(i, i % 2, 0, 0, 0, 0, i % 2) for i in range(513)]
        self.assertEqual(search(rows[:-1], list(range(6)), [6])[0], [1])
        winner, family = search(rows, list(range(6)), [6])
        self.assertEqual(winner, [0])
        self.assertEqual(family["trials"], [])
        self.assertEqual(family["status"], "work_limit")

    def test_all_three_bit_boolean_functions(self):
        retained = [0, 1, 2, 3]
        bits = list(product(range(2), repeat=3))
        for labels in product(range(2), repeat=len(bits)):
            rows = [(i, *word, labels[i]) for i, word in enumerate(bits)]
            legal = {}
            for width in range(len(retained) + 1):
                for columns in combinations(retained, width):
                    image = {tuple(r[c] for c in columns) for r in rows}
                    extended = {tuple(r[c] for c in (*columns, 4)) for r in rows}
                    if len(image) == len(extended):
                        legal[columns] = len(image) * (width + 2)
            minimal = {s for s in legal if not any(set(t) < set(s) for t in legal)}
            winner, family = search(rows, retained, [4])
            self.assertEqual(legal[tuple(winner)], min(legal.values()))
            attempted = [tuple(t["columns"]) for t in [family["seed"], *family["trials"]]]
            self.assertEqual(len(attempted), len(set(attempted)))
            self.assertEqual(set(attempted) & legal.keys(), minimal)
            self.assertEqual(family["status"], "complete")


class DecoderUseArithmetic(TestCase):
    def test_absent_measurement_is_not_an_empty_measured_domain(self):
        from scripts.v18_capability_evidence import DistinctionUses
        from tests.bench.v14_program_process import Evidence

        evidence = Evidence()
        def summary(version):
            report = DistinctionUses(version).report(evidence)
            return report["domains"]["computation"]["smaller_decoder"]

        self.assertIsNone(summary(1))
        evidence.decoder_choices = {}
        self.assertIsNone(summary(0))
        self.assertEqual(summary(1)["selected_operations"], 0)

    def test_distinct_operations_and_both_ends_of_each_reuse(self):
        from scripts.v18_capability_evidence import decoder_usage

        a, b, c = keys = [(i, i + 10, 1) for i in range(3)]
        choices = {key: dict(choice=(8, 6), sources={prior}) for key, prior in zip(keys, [None, a, b])}
        for levels in product(range(3), repeat=3):
            read = [k for k, n in zip(keys, levels) if n >= 1]
            adopted = [k for k, n in zip(keys, levels) if n == 2]
            summary, links = decoder_usage(choices, read * 3, adopted * 2)
            self.assertEqual(links, {b: a, c: b})
            self.assertEqual(summary["selected_operations"], 3)
            self.assertEqual(summary["read_operations"], len(read))
            self.assertEqual(summary["adopted_operations"], len(adopted))
            self.assertEqual(summary["verified_transfers"], 2)
            for name, threshold in (("read_again", 1), ("adopted_again", 2)):
                expected = sum(min(x, y) >= threshold for x, y in zip(levels, levels[1:]))
                self.assertEqual(summary[name], expected)

    def test_incomplete_or_ambiguous_origins_do_not_prove_reuse(self):
        from scripts.v18_capability_evidence import decoder_usage

        self.assertEqual(decoder_usage(None, [], []), (None, {}))
        a, b, c = keys = [(i, i + 10, 1) for i in range(3)]
        choices = {a: dict(choice=1, sources=set()), b: dict(choice=1, sources={None, a}),
                   c: dict(choice=1, sources={a, b})}
        summary, links = decoder_usage(choices, keys, keys)
        self.assertEqual(links, {})
        self.assertEqual(summary["ambiguous_origins"], 2)
        self.assertEqual(summary["unmeasured_operations"], 1)
        self.assertEqual(summary["adopted_again"], 0)
        with self.assertRaises(ValueError):
            decoder_usage(choices, [b], [a])
        with self.assertRaises(ValueError):
            decoder_usage(choices, [(*a[:2], 2)], [])
        for bad in ((0, 20, 1), (2, 21, 2)):
            with self.assertRaises(ValueError):
                decoder_usage({a: choices[a], bad: dict(choice=1, sources={a})}, [], [])
