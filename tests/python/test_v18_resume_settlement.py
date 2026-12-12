"""Finite work partitions and budget arithmetic, without native or game fixtures."""
from copy import deepcopy
import unittest

from scripts.v18_resume_settlement import settled_counts, settlement_step, terminal_reason


def partition(waiting, *, learned=0, reused=0, failed=0, closed=()):
    roots = {name: dict(status=status, before=name, sequence=i, response=name, dispatch=name, decision=name)
             for i, (name, status) in enumerate(waiting.items(), 1)}
    counts = dict(N=len(waiting) + learned + reused + failed, L=learned, R=reused,
                  **{k: list(waiting.values()).count(k) for k in "FTO"})
    counts["F"] += failed
    return dict(open=roots, counts=counts,
                closed=[dict(event=name, dispatch=name, verdict=verdict) for name, verdict in closed])


class ResumeSettlement(unittest.TestCase):
    def test_budgets_have_different_denominators(self):
        public = dict(max_public_commands=6)
        limited = dict(max_public_commands="unlimited", max_ordinary_actions=5)
        self.assertEqual("public_limit", terminal_reason(public, 6, 4, "NOT_FINISHED"))
        self.assertIsNone(terminal_reason(limited, 6, 4, "NOT_FINISHED"))
        self.assertEqual("ordinary_limit", terminal_reason(limited, 7, 5, "NOT_FINISHED"))
        self.assertEqual("terminal_observation", terminal_reason(limited, 6, 4, "WIN"))
        for policy in (public, limited):
            with self.assertRaises(ValueError):
                terminal_reason(policy, 7, 6, "NOT_FINISHED")

    def test_delayed_work_and_reclassified_failure(self):
        original = partition({"a": "T", "b": "F"}, reused=2, failed=1)
        staged = partition({"a": "O"}, learned=1, reused=2, failed=1, closed=[("b", "L")])
        final = partition({}, learned=1, reused=3, failed=1, closed=[("a", "R")])
        self.assertEqual(1, settled_counts(original, 5)["F"])
        self.assertEqual({"b"}, set(settlement_step(original, staged, 5)))
        self.assertEqual({"a"}, set(settlement_step(staged, final, 5)))
        self.assertEqual({}, settlement_step(final, partition({}, learned=1, reused=3, failed=1), 5))

    def test_disappearing_duplicate_and_misattributed_verdicts(self):
        start = partition({"q": "T"}, reused=1)
        valid = partition({}, learned=1, reused=1, closed=[("q", "L")])
        self.assertEqual("L", settlement_step(start, valid, 2)["q"]["verdict"])
        for wrong in (
            partition({}, learned=1, reused=1),
            partition({}, learned=1, reused=1, closed=[("q", "L"), ("q", "L")]),
            partition({}, learned=1, reused=1, closed=[("other", "L")]),
            partition({}, learned=1, reused=1, closed=[("q", "R")]),
            partition({}, learned=2, reused=1, closed=[("q", "L")]),
            partition({"other": "O"}, reused=1),
        ):
            with self.assertRaises(ValueError):
                settlement_step(start, wrong, 2)
        tampered = deepcopy(valid)
        tampered["closed"][0]["dispatch"] = "other"
        with self.assertRaises(ValueError):
            settlement_step(start, tampered, 2)

    def test_no_changed_original_inputs(self):
        initial = partition({"q": "T"})
        for name in ("sequence", "before", "response", "dispatch", "decision"):
            changed = partition({"q": "O"})
            changed["open"]["q"][name] = None
            with self.assertRaises(ValueError):
                settlement_step(initial, changed, 1)

    def test_counts_must_identify_remaining_work(self):
        state = partition({"q": "T"})
        for invalid in (dict(T=0, O=1), dict(T=0, F=1), dict(T=True), dict(N=0), dict(T=-1, L=2)):
            with self.assertRaises(ValueError):
                settled_counts(dict(state, counts=dict(state["counts"], **invalid)), 1)
