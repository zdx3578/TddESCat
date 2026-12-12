"""Finite words, identity hashes, eligibility and action-count arithmetic only."""

import unittest
from hashlib import sha256
from itertools import product
from pathlib import Path

from scripts.v18_public_pair import (
    check_intervention_identity, official_pin, prefix_cut, prefix_scope, remaining_budget, selected_public,
)


class PrefixTest(unittest.TestCase):
    def test_group_and_full_command_bind_the_original_utf8_identifier(self):
        name, word = "λ", "abc"
        key = "e-" + sha256(name.encode("utf-8")).hexdigest()[:16] + "-" + word
        check_intervention_identity(name, name, word, key)
        for source, group, suffix in ((name, "μ", word), ("μ", "μ", word), (name, name, "abc2"),
                                      (None, None, word), ("", "", word), (name, None, word)):
            with self.assertRaises(ValueError):
                check_intervention_identity(source, group, suffix, key)

    def test_template_and_budget_are_each_required_for_a_sealed_prefix(self):
        for shared, flags in product((0, 1, 2), product((False, True), repeat=4)):
            scope = prefix_scope(shared, *flags)
            expected = bool(shared) and all(flags)
            self.assertEqual(scope, "sealed_bounded_prefix" if expected else "descriptive_only")

    def test_attempt_selection_rejects_missing_or_mismatched_retry_metadata(self):
        game = next(iter(official_pin()["games"]))
        identity = dict(game=game, ordinary_action_budget=2)
        root = Path("root")
        self.assertEqual(selected_public(root, identity, dict(game_id=game)), root/game/"public")
        for invalid in (dict(selected_attempt="../"), dict(selected_attempt=None), dict(selected_attempt="transport-retry"),
                        dict(discarded_transport_attempt=None),
                        dict(selected_attempt="transport-retry", discarded_transport_attempt=None),
                        dict(selected_attempt="transport-retry", discarded_transport_attempt=dict(game_id=""))):
            with self.assertRaises(ValueError):
                selected_public(root, identity, dict(game_id=game, **invalid))

    def test_window_ranges_do_not_shift_a_short_tail_or_skip_a_step(self):
        from scripts.v14_public_windows import checked_window_ranges

        for length in range(1, 32):
            ids = list(range(1, length + 1))
            chunks = [ids[n:n + 5] for n in range(0, length, 5)]
            self.assertEqual(checked_window_ranges(chunks, length), [(a[0], a[-1]) for a in chunks])
            with self.assertRaises(ValueError):
                checked_window_ranges(chunks + [[]], length)
            for omitted in range(length):
                truncated = ids[:omitted] + ids[omitted + 1:]
                with self.assertRaises(ValueError):
                    checked_window_ranges([truncated[n:n + 5] for n in range(0, length, 5)], length)
        for chunks in ([[True]], [[1, 1]], [[1, 2], [3, 4, 5]], [[1, 2, 3, 4], [5, 6]]):
            with self.assertRaises(ValueError):
                checked_window_ranges(chunks, sum(map(len, chunks)))

    def test_strategy_compares_policy_parameters_after_deployment(self):
        import tomllib
        from copy import deepcopy
        from scripts.v18_public_pair import strategy_digest

        config = Path(__file__).resolve().parents[2] / "config/v14_public25.toml"
        source = tomllib.loads(config.read_text())
        with self.assertRaises(ValueError):
            strategy_digest(source)
        deployed = deepcopy(source)
        for section, fields in (("learning", ("engine", "policy_file")), ("compute", source["compute"])):
            for field in fields:
                deployed[section][field] = str((config.parent / source[section][field]).resolve())
        before = deepcopy(deployed)
        expected = strategy_digest(deployed)
        self.assertEqual(deployed, before)
        deployed["environment"]["base_url"] += "1"
        deployed["learning"]["engine"] += ".next"
        self.assertEqual(strategy_digest(deployed), expected)
        for group, knob in (("search", "history_lengths"), ("planning", "autonomous"),
                            ("learning", "batch_confirmed_events"), ("execution", "one_inflight_per_guid")):
            other = deepcopy(deployed)
            del other[group][knob]
            self.assertNotEqual(strategy_digest(other), expected)

    def test_incomplete_timer_reports_only_an_observed_sum(self):
        from scripts.v18_public_pair import prefix_workload
        rows = [dict(event=i, decision_seconds=value) for i, value in enumerate((0.5, None, 4.0))]
        times = prefix_workload(rows, {0, 1})["times"]["decision_seconds"]
        self.assertEqual((times["observations"], times["missing"], times["observed_sum"]), (1, 1, 0.5))
        self.assertIsNone(times["total"])

    def test_first_unequal_letter_cuts_both_words(self):
        symbols = tuple(product(range(2), repeat=2))
        words = [w for n in range(4) for w in product(symbols, repeat=n)]
        for a, b in product(words, repeat=2):
            shared = max(k for k in range(min(len(a), len(b)) + 1) if a[:k] == b[:k])
            if shared == min(len(a), len(b)):
                reason = "end" if a == b else "length"
            else:
                reason = "observation" if a[shared][0] == b[shared][0] else "command"
            self.assertEqual(prefix_cut(a, b), (shared, reason))

    def test_command_break_precedes_outcomes(self):
        class NoComparison:
            def __eq__(self, other):
                raise AssertionError("A divergent action cannot be paired with the other outcome")

        def letters(first):
            yield 1, 1
            yield first, NoComparison()
            raise AssertionError("Pairing resumed after a divergence")

        self.assertEqual(prefix_cut(letters(1), letters(2)), (1, "command"))

    def test_all_visible_components_and_frame_order_matter(self):
        x = ((1, 2), 4, 7, False, (2, 4), ((1, 2), (3, 4)))
        for i in range(len(x)):
            alternate = x[:i] + (None,) + x[i+1:]
            self.assertEqual(prefix_cut([(1, x)], [(1, alternate)]), (0, "observation"))
        for alternate in ((x[-1][0],), tuple(reversed(x[-1])), ((1, 1), x[-1][-1])):
            self.assertEqual(prefix_cut([(1, x)], [(1, (*x[:-1], alternate))]), (0, "observation"))

    def test_no_budget_credit_for_discarded_charges(self):
        for total, earlier, selected in product(range(5), repeat=3):
            if selected > 0 and earlier + selected <= total:
                self.assertEqual(remaining_budget(total, earlier, selected), total - earlier)
            else:
                with self.assertRaises(ValueError):
                    remaining_budget(total, earlier, selected)
        for invalid in (-1, True, 1.5, None):
            with self.assertRaises(ValueError):
                remaining_budget(5, invalid, 1)
