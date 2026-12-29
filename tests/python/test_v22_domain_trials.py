"""No prediction votes on a command. All settled and unavailable cases count."""
from collections import Counter
from hashlib import sha256
from tempfile import TemporaryFile
from unittest import TestCase

import numpy as np

from scripts.v22_domain_reads import domain_reads, settle_domain
from scripts.v22_phase_trials import Log
from tests.bench.v22_domain_trials import Counts, intervention, run_sdk, select, Trial
from tests.python.test_v22_domain_reads import HISTORY, scenario
from tests.python.test_v22_domain_reads import seal as sign


class TrialTests(TestCase):
    def test_spurious_question_blocks_dispatch(self):
        calls = []

        class Inputs:
            def call(self, game, request):
                calls.append(request.step)
                return dict(action_input=dict(id=0, data={}), frame=[[[9, 9, 0]]], full_reset=True,
                            levels_completed=0, win_levels=1, state="NOT_FINISHED", available_actions=[1, 2])

        before = []

        def producer(**message):
            if message["op"] == "open":
                before.append(message["event"])
                return dict(anchor=before[0], sequence=0, native={})
            issue = sign(dict(rows=[], anchor=before[0], before=before[0], reads=[before[0]],
                              command=message["command"], extent=[1, 3], image=sha256(bytes([9, 9, 0])).hexdigest()))
            return dict(action=dict(id=1), generated_read_version=1, generated_reads=issue,
                        before_ref=before[0], domain=dict(rows=[]), baseline={}, extra={})

        with TemporaryFile() as stream:
            trial = Trial(Log(stream, "a0", True), producer, {})
            with self.assertRaisesRegex(ValueError, "wrong, forged or absent"):
                run_sdk(trial, Inputs(), dict(game="fixture", budget=1))
            self.assertEqual(calls, [0])

    def test_menu_balances_only_after_the_initial_doublet(self):
        issued = Counter()
        rows = []
        for i in range(6):
            c = select(issued, [5, 6, 1, 3, 7])
            issued[tuple(c)] += 1
            rows.append(c[0])
        self.assertEqual(rows, [1, 1, 3, 5, 3, 5])
        self.assertEqual(select(Counter({(2, -1, -1): 1}), [1, 2]), [2, -1, -1])
        self.assertEqual(select(Counter({(2, -1, -1): 1}), [4, 5]), [4, -1, -1])
        self.assertIsNone(select(issued, [6, 7]))

    def test_unknowns_and_negative_examples_are_not_support(self):
        prefix, old = scenario(HISTORY)
        claim = domain_reads(prefix, old)
        answers = settle_domain(claim, np.array([4, 1, 0]), "a10")
        wanted = intervention(prefix, old, claim, answers)
        self.assertEqual(wanted["sources"], ["a3", "a5"])
        self.assertEqual(wanted["veto"], [[1, 2]])
        self.assertEqual(len(wanted["programs"]), 1)
        counts = Counts()
        counts.add(claim, answers)
        counts.add(claim, settle_domain(claim, None, "a10"))
        counts.add(None, None)
        unknown = domain_reads(*scenario(HISTORY[:3], 2))
        counts.add(unknown, settle_domain(unknown, np.array([4, 4, 0]), "a4"))
        summary = counts.report()
        self.assertEqual(summary["steps"]["no_opportunity"], 1)
        self.assertEqual(summary["groups"]["refuted"], 1)
        self.assertEqual(summary["cells"]["unknown"], 2)
        self.assertEqual(summary["cells"]["unavailable"], 2)
        self.assertEqual(summary["cells"]["right_wrong"], 1)
        self.assertEqual(summary["cells"]["wrong_right"], 1)
        self.assertEqual(summary["unique_declared_sites"], 2)
        self.assertEqual(summary["unique_paid_sites"], 2)
        answers["uses"][0]["actual"] = [4]
        self.assertRaises(ValueError, counts.add, claim, answers)
