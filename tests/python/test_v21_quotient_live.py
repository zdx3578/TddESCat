"""Exercise the scorer on real public pixels; never launch a game in unit tests."""
from collections import Counter
import unittest

from tests.bench.v21_quotient_live import ROOT, freeze, grid_to_screen, report, score
from tests.bench.v21_unseen_protocol import Issue, development, events, visible_truth


def example(click=False):
    for path in sorted(development(ROOT, "third").glob("*.jsonl.gz")):
        prior = None
        for item in events(path):
            if isinstance(item, Issue):
                issued = item
            else:
                if item.aligned and (not click or issued.command[0] == 6):
                    changes = visible_truth(prior, item)
                    if changes or click:
                        return prior, issued.command, item, [list(row) for row in sorted(changes)]
                prior = item
    raise ValueError("missing archived public example")


class QuotientLiveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prior, command, cls.reply, edits = example()
        cls.packet = dict(command=list(command), base=list(command), route="recorded", edits=edits,
                          held=False, lifted=edits[:1], targets=[], lift_decision=False, lift_targets=[])

    def test_incremental_credit(self):
        frozen = freeze(self.packet, self.prior)
        counts = score(frozen, self.prior, self.reply)
        self.assertEqual((counts["exact_nonempty"], counts["gained"], counts["lifted_hits"]), (1, 1, 1))
        self.assertEqual(counts["changed"], 0)
        self.assertEqual(counts["lift_control_steps"], 0)
        self.assertIsNone(report(Counter())["商算子改选目标全部命中率"])

    def test_click_grid(self):
        prior, command, _, _ = example(click=True)
        self.assertEqual(grid_to_screen(command, prior), command)
        with self.assertRaises(ValueError):
            grid_to_screen([6, prior.width, 0], prior)

    def test_unbound_and_duplicate_writes(self):
        first = self.packet["edits"][0]
        damaged = [*first[:2], first[3], first[2]]
        for invalid in (dict(edits=[]), dict(held=True), dict(edits=[first, first]),
                        dict(edits=[damaged]), dict(lift_decision=True)):
            with self.assertRaises(ValueError):
                freeze(dict(self.packet, **invalid), self.prior)

    def test_abstention(self):
        frozen = freeze(dict(self.packet, edits=[], lifted=[]), self.prior)
        counts = score(frozen, self.prior, self.reply)
        self.assertEqual((counts["unknown"], counts["held"], counts["correct_holds"]), (1, 0, 0))
        self.assertEqual(counts["missed"], counts["actual"])
        self.assertEqual(counts["exact_nonempty"], 0)
