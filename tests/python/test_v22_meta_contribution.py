"""Withdrawal contracts on finite tables. No game labels, files or SDK."""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
from tempfile import TemporaryFile
import unittest

from scripts.v22_meta_contribution import answer
from scripts.v22_meta_kernel import Kernel
from scripts.v22_meta_session import freeze, Session
from tests.python.test_v22_meta_kernel import COMMAND, factor, position


PREFIX = (1, 3, 4, 6, 7)


def prefix(values=PREFIX, **options):
    kernel = Kernel((100,), position(0), factor, paired=True, **options)
    for place in values:
        kernel.pay(kernel.ask(COMMAND), position(place))
    return kernel


class ContributionTests(unittest.TestCase):
    def test_measured_credit_charges_only_the_retained_job(self):
        model = prefix(measured=True)
        ticket = model.ask(COMMAND)
        owner = next(p for p in ticket.pairs if p.owner)
        kind = owner.trial.primary.kind
        total = model.meter["charged_work"]
        prior = model.router.evidence["advance", kind].work
        model.pay(ticket, position(9))
        work = 1 + owner.trial.primary.rows
        self.assertEqual(model.meter["charged_work"]-total, work)
        self.assertEqual(model.router.evidence["advance", kind].work-prior, work)
        self.assertEqual(model.meter["charged_verification_rows"] + model.meter["credited_pairs"],
                         model.meter["charged_work"])
        with self.assertRaises(ValueError):
            prefix(feedback=False, measured=True)

    def test_withdrawal_reopens_displaced_search_and_preserves_siblings(self):
        model = prefix()
        ticket = model.ask(COMMAND)
        first, second = ticket.pairs
        self.assertEqual(ticket.answer, position(9))
        self.assertTrue(first.owner)
        self.assertFalse(second.owner)
        self.assertEqual(len(first.applicable), 2)
        self.assertIsNone(first.replacement)
        # Either of the two incomparable projections suffices on its own.
        self.assertEqual(len(first.singles), 2)
        self.assertTrue(all(o and o.endpoint == ticket.answer for _, o in first.singles))
        self.assertEqual(second.trial.primary.kind, "lift")
        self.assertEqual(second.trial.alternative.kind, "rebind")
        self.assertFalse(second.applicable)
        self.assertTrue(second.reopened)
        self.assertGreater(second.trial.alternative.rows, 0)
        self.assertFalse(any(o in ticket.offers for o in second.reopened))
        before = model.meter.copy()
        result = model.pay(ticket, position(9))
        a, b = result["contributions"]
        self.assertEqual((a["net"], b["net"]), (1, 0))
        self.assertTrue(a["charged"])
        self.assertFalse(b["charged"])
        self.assertEqual(b["state"], "inapplicable")
        self.assertEqual(model.meter["net/rebind"]-before["net/rebind"], 1)
        self.assertEqual(model.meter["credited_pairs"]-before["credited_pairs"], 1)

    def test_displaced_search_can_supply_the_only_correct_choice(self):
        kernel = prefix((2, 1, 0, 2, 1, 97, 98, 0, 1, 3, 4, 6, 5, 7, 6, 8, 7, 9, 10))
        ticket = kernel.ask(COMMAND)
        primary = next(p for p in ticket.pairs if p.owner)
        self.assertFalse(primary.applicable)
        self.assertIsNone(ticket.selected)
        self.assertEqual(ticket.answer, position(10))
        self.assertEqual(primary.trial.primary.kind, "lift")
        self.assertEqual(primary.trial.alternative.kind, "rebind")
        self.assertIn(primary.replacement, primary.reopened)
        self.assertEqual(primary.replacement.endpoint, position(12))
        self.assertFalse(any(o.endpoint == position(12) for o in ticket.offers))
        payment = kernel.pay(ticket, position(12))
        row = next(r for r in payment["contributions"] if r["charged"])
        self.assertEqual(row["state"], "inapplicable")
        self.assertEqual(row["net"], -1)
        self.assertNotIn(primary.replacement.program, [p for p, _ in kernel.support.values()])

    def test_identical_prediction_no_credit_and_wrong_change_costs_one(self):
        first, second = prefix(), prefix()
        a, b = first.ask(COMMAND), second.ask(COMMAND)
        self.assertEqual(freeze(a), freeze(b))
        win = first.pay(a, position(9))
        loss = second.pay(b, position(7))
        self.assertEqual(win["contributions"][0]["net"], 1)
        self.assertEqual(loss["contributions"][0]["net"], -1)
        self.assertEqual(second.meter["paired_lost"], 1)
        ticket = first.ask(COMMAND)
        self.assertGreater(len(ticket.pairs), 1)
        self.assertTrue(all(answer(ticket.before, p.replacement) == ticket.answer for p in ticket.pairs))
        paid = first.pay(ticket, position(10))["contributions"]
        self.assertEqual(sum(p["charged"] for p in paid), 1)
        self.assertEqual({p["state"] for p in paid}, {"used", "unused"})
        self.assertTrue(all(p["same"] and not p["net"] for p in paid))

    def test_freeze_before_receive_rejected_receipt_repeat_and_boundary(self):
        model = prefix()
        issue = model.ask(COMMAND)
        original = json.dumps(freeze(issue))
        self.assertNotIn("correct", original)
        with self.assertRaises(ValueError):
            model.pay(replace(issue, pairs=()), position(9))
        with self.assertRaises(ValueError):
            model.pay(issue, position(9), windows=(position(7),))
        self.assertEqual(json.dumps(freeze(issue)), original)
        model.seen.add((issue.command, issue.before))
        result = model.pay(issue, position(9))
        self.assertFalse(any(p["charged"] for p in result["contributions"]))
        with self.assertRaises(ValueError):
            model.pay(issue, position(9))
        ticket = model.ask(COMMAND)
        count = model.meter["credited_pairs"]
        self.assertEqual(model.pay(ticket, None)["status"], "boundary")
        self.assertEqual(model.meter["credited_pairs"], count)
        self.assertEqual(prefix().ask((7, -1, -1)).pairs, ())

    def test_costs_and_reactivation_have_witnesses(self):
        costs = []
        model = prefix(PREFIX + (9, 10, 12, 13, 15, 16, 18, 19, 21, 28, 35, 49, 65, 70, 80),
                       profile=costs.append)
        self.assertGreater(model.meter["condition/deferred"], 0)
        self.assertGreater(model.meter["reactivated"], 0)
        self.assertTrue(all(c["elapsed_ns"] >= 0 and c["process_peak_kib"] > 0 for c in costs))
        self.assertEqual(model.meter["alternative_rows"], sum(c["rows"] for c in costs if not c["retained"]))
        self.assertTrue(all(n[:3] == (c["event"], c["scope"], c["kind"])
                            for c in costs for n in c["created"]))

    def test_search_branch_has_no_writable_aliases(self):
        kernel = prefix(seed=431)
        solver = kernel.solver
        branch = solver.fork()
        self.assertIsNot(branch.router, solver.router)
        self.assertEqual(branch.router.random.getstate(), solver.router.random.getstate())
        branch.router.random.random()
        branch.router.pay("advance", "rebind", 1, 1)
        branch.memory.compiled.clear()
        branch.memory.recurrent["other"] += 1
        branch.native.proofs.clear()
        branch.agenda.offer("x", lambda: None)
        self.assertNotEqual(branch.router.random.getstate(), solver.router.random.getstate())
        self.assertNotEqual(branch.router.evidence, solver.router.evidence)
        self.assertNotIn("other", solver.memory.recurrent)
        self.assertTrue(solver.native.proofs)
        self.assertFalse(solver.agenda.jobs)
        self.assertEqual(branch.meter, Counter())
        with self.assertRaises(ValueError):
            prefix(coupled=True)

    def test_instrumentation_alone_preserves_order_and_native_memory(self):
        for options in ({}, {"fixed": True}, {"seed": 431}, {"learn": False}):
            observed = prefix((), feedback=False, **options)
            original = Kernel((100,), position(0), factor, **options)
            for place in (*PREFIX, 9, 10, 12, 13, 15, 16, 18, 19, 21, 28, 35, 49):
                a, b = observed.ask(COMMAND), original.ask(COMMAND)
                self.assertEqual((a.answer, a.selected, a.probe), (b.answer, b.selected, b.probe))
                x, y = observed.pay(a, position(place)), original.pay(b, position(place))
                self.assertEqual(x["routes"], y["routes"])
                self.assertEqual(observed.native.proofs, original.native.proofs)
                self.assertEqual(observed.router.evidence, original.router.evidence)

    def test_live_journal_contains_both_programs_before_settlement(self):
        gate = type("Gate", (), dict(factor=staticmethod(factor)))()
        with TemporaryFile() as f:
            live = Session(gate, f, live=True)
            live.start((100,), position(0))
            previous = 0
            for place in (*PREFIX, 9):
                live.issue(COMMAND, (100,), position(previous))
                f.seek(0)
                issue = json.loads(f.readlines()[-1])
                self.assertEqual(issue["kind"], "issue")
                live.settle(COMMAND, True, (100,), (position(place),))
                previous = place
            pairs = issue["record"]["comparisons"]
            self.assertEqual(sum(p["owner"] for p in pairs), 1)
            self.assertEqual(pairs[0]["without"]["answer"], sha256(position(7)).hexdigest())
            self.assertTrue(pairs[1]["displaced"]["outputs"])
            for pair in pairs:
                for side in ("retained", "displaced"):
                    for program in pair[side]["outputs"]:
                        self.assertLess(max(program["roots"]), issue["record"]["event"])
                        self.assertTrue(program["rules"])
            self.assertEqual(live.report()["counts"]["gained"], 1)
            self.assertFalse(live.report()["authority"])


if __name__ == "__main__":
    unittest.main()
