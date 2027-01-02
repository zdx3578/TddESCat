"""Method competition is sealed before an endpoint, including the reopened rival."""
from hashlib import sha256
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.v22_meta_choice import Candidate, Competition, reconcile
from tests.bench.v22_consensus_review import independent
from tests.python.test_v22_meta_history import runner, step


def prompt(n):
    return SimpleNamespace(ticket=SimpleNamespace(command=(1, -1, -1), event=n, answer=b"a"))


def paid(n, after, *, novel=True):
    return dict(event=n, outcome=sha256(after).hexdigest(), novel=novel)


def example(i):
    x = (i-1)//2
    return (1, [3 if x in (3, 9, 11) else 1, x]) if i % 2 else (2, [0, x+1])


class SelectionTests(unittest.TestCase):
    def test_consensus_is_paid_without_lending_its_receipt_to_the_competition(self):
        model = runner(choice="consensus")
        for i in range(1, 5):
            step(model, example(i))
        command = (1, -1, -1)
        model.issue(command, (1, 2), model.kernel.before)
        self.assertIsNone(model.competition.pending.selected)
        self.assertEqual(model.consensus.reason, "agreed")
        self.assertEqual(model.consensus.answer, bytes([1, 2]))
        record = json.loads(model.stream.getvalue().splitlines()[-1])["record"]
        self.assertEqual(independent(record), record["consensus"])
        record["recall"]["admission"] = []
        with self.assertRaisesRegex(ValueError, "inactive term"):
            independent(record)
        result = model.settle(command, True, (1, 2), (bytes([1, 2]),))
        self.assertTrue(result["consensus"]["correct"])
        self.assertFalse(result["competition"]["correct"])
        self.assertIsNone(model.consensus)
        self.assertFalse(model.report()["authority"])

    def test_conflicting_detectors_and_existing_authority(self):
        ticket = SimpleNamespace(command=(1, -1, -1), event=4, selected=None, answer=b"a")
        plan = SimpleNamespace(ticket=ticket, admitted=[], picks={"split": None})
        prediction = SimpleNamespace(ticket=ticket, rule="one", use=True, validation=2, answer=b"b")
        rule = SimpleNamespace(permission=((1,), 3), key="two", candidate=b"c")
        tests = SimpleNamespace(event=4, command=ticket.command, tests=[rule])
        outcome = reconcile(plan, prediction, tests, None)
        self.assertEqual((outcome.answer, outcome.reason, outcome.explicit), (b"a", "conflict", False))
        rule.candidate = b"b"
        self.assertEqual(reconcile(plan, prediction, tests, None).answer, b"b")
        ticket.selected = 0
        self.assertEqual(reconcile(plan, prediction, tests, None).answer, b"a")
        ticket.selected = None
        rule.permission = ((1,), 4)
        with self.assertRaises(ValueError):
            reconcile(plan, prediction, tests, None)

    @patch("scripts.v22_meta_choice.candidates")
    def test_aliases_have_one_account_and_withdraw_together(self, make):
        c = Competition()
        make.return_value = [Candidate("x", b"x", (1,), 8), Candidate("alias", b"x", (2,), 1),
                             Candidate("y", b"y", (3,), 2)]
        a = prompt(1)
        first = c.issue(a)
        self.assertEqual((first.answer, first.probe.methods), (b"a", ("alias", "x")))
        self.assertIsNone(first.without)
        result = c.settle(a, paid(1, b"x"), b"x")
        self.assertFalse(result["exclusive"] or result["recovered"])
        self.assertEqual(len(c.credit), 1)
        b = prompt(2)
        second = c.issue(b)
        self.assertEqual((second.answer, second.probe.methods, second.without.methods),
                         (b"x", ("y",), ("alias", "x")))
        c.settle(b, paid(2, b"y"), b"y")
        d = prompt(3)
        third = c.issue(d)
        self.assertEqual((third.selected, third.without.methods), (third.probe, ("y",)))
        seal = third.seal()
        c.settle(d, paid(3, b"y"), b"y")
        self.assertEqual(third.seal(), seal)
        self.assertEqual((c.meter["gained"], c.meter["lost"], c.meter["work"]), (2, 1, 4))
        self.assertEqual(c.issue(prompt(4)).answer, b"y")

    @patch("scripts.v22_meta_choice.candidates")
    def test_unpaid_foreign_duplicate_and_boundary(self, make):
        c = Competition()
        make.return_value = [Candidate("selector", b"x", (2,), 1)]
        plan = prompt(1)
        c.issue(plan)
        with self.assertRaises(ValueError):
            c.issue(plan)
        with self.assertRaises(ValueError):
            c.settle(prompt(1), paid(1, b"x"), b"x")
        with self.assertRaises(ValueError):
            c.settle(plan, paid(1, b"a"), b"x")
        c.settle(plan, paid(1, b"x", novel=False), b"x")
        self.assertFalse(c.credit)
        next_plan = prompt(2)
        c.issue(next_plan)
        c.settle(next_plan, dict(event=2, status="boundary"), None)
        self.assertFalse(c.credit)
        c.issue(prompt(3))
        c.settle(c.pending.plan, paid(3, b"x"), b"x")
        other = prompt(4)
        self.assertEqual(c.issue(other).answer, b"x")
        self.assertFalse(c.settle(other, paid(4, b"x"), b"x")["recovered"])

    def test_only_previously_confirmed_hit_defers_construction(self):
        compare, timed = runner(choice="compare"), runner(choice="schedule")
        for i in range(1, 25):
            self.assertEqual(step(compare, example(i))[1], step(timed, example(i))[1])
        self.assertEqual(compare.digest.digest(), timed.digest.digest())
        plan, result = step(timed, example(25))
        full = step(compare, example(25))[1]
        self.assertEqual(result["competition"], full["competition"])
        self.assertTrue(result["competition"]["recovered"])
        self.assertIn("covered_by", result["sources"]["demand"])
        self.assertNotIn("covered_by", full["sources"]["demand"])
        self.assertEqual((result["problem"], result["recall"], result["sources"]["revision"]),
                         (full["problem"], full["recall"], full["sources"]["revision"]))
        self.assertEqual(timed.report()["counts"]["avoided_fits"], 1)
        self.assertEqual(compare.reader.meter["consumed_problems"], timed.reader.meter["consumed_problems"]+1)
        self.assertLess(max(plan.picks["split"].roots), plan.ticket.event)
        timed.withdraw_support(1)
        self.assertFalse(timed.competition.credit)
        self.assertIn(1, timed.history.retired)

    def test_wrong_selected_recall_still_opens_a_problem(self):
        model = runner(choice="schedule")
        for i in range(1, 25):
            step(model, example(i))
        command = (1, -1, -1)
        model.issue(command, (1, 2), model.kernel.before)
        with self.assertRaises(ValueError):
            model.withdraw_support(1)
        verdict = model.settle(command, True, (1, 2), (bytes([4, 12]),))
        self.assertFalse(verdict["competition"]["correct"])
        self.assertNotIn("covered_by", verdict["sources"]["demand"])
        self.assertEqual(model.reader.meter["avoided_fits"], 0)
        model.start((1, 2), bytes(2))
        self.assertFalse(model.competition.credit)

    def test_invalid_combinations(self):
        with self.assertRaises(ValueError):
            runner(choice="schedule", sources=False)
        with self.assertRaises(ValueError):
            runner(choice="schedule", recall=False)
        with self.assertRaises(ValueError):
            runner(choice="on")
