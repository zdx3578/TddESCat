"""Exhaustive primary classification of finite sets of consumer changes."""

from collections import Counter
from itertools import product
import unittest

from scripts.v14_public_validation import receipt_learning_effects
from scripts.v14_public_windows import learning_effect_counts, learning_effect_summary


class LearningEffectTest(unittest.TestCase):
    def test_primary_is_exclusive_even_when_effects_overlap(self):
        consumers = ("receipt_pixel_query", "continuing_history_protocol",
                     "frontier_binding", "candidate_evaluation")
        names = ("source", "protocol", "observation", "revision")
        priorities = ("revision", "reuse", "observation", "protocol", "source")
        counts = Counter()
        for *mask, adopted in product((False, True), repeat=5):
            changes = [dict(consumer=c) for c, used in zip(consumers, mask) if used]
            active = {k for k, used in zip(names, mask) if used}
            if adopted:
                active.add("reuse")
            effects = receipt_learning_effects(changes, [1] if adopted else [])
            self.assertEqual(effects["primary"], next((k for k in priorities if k in active), "unresolved"))
            counts[effects["primary"]] += 1
        self.assertEqual(sum(counts.values()), 32)
        line = learning_effect_summary(dict(primary=counts, confirmed=32, events={"verified_reuse": range(16)}))
        for text in ("纯来源新增 1 次", "历史协议 2 次", "新增观测 4 次", "用途修订 16 次",
                     "复用 8 次", "未判明 1 次", "待核 0 次", "已验证复用共 16 次"):
            self.assertIn(text, line)

    def test_pending_audit_is_distinct_from_unchanged(self):
        pending = learning_effect_counts([{}])
        self.assertEqual(pending["primary"], {"unverified": 1})
        self.assertIn("未判明 0 次，待核 1 次", learning_effect_summary(pending))
        for invalid in ({"unknown": 1}, {}, {"source": 1, "reuse": 1}):
            with self.assertRaises(ValueError):
                learning_effect_summary(dict(pending, primary=invalid))
