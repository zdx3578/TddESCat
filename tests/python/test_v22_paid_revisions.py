"""逐成员复核反例、撤证、旧键重现和独立的首次实付。"""
from collections import Counter
from copy import deepcopy
from unittest import TestCase

from scripts.v22_blind_reads import Measurements
from scripts.v22_paid_revisions import Revisions, dropped_input, repayment, summarize
from tests.python.test_v22_generated_methods import episode


def source():
    old = dict(id="old", binding="a", purpose="calculation", method="rule", ports=[1], sequence=4,
               events=["a", "b"], groups=["A", "B"], members=[2], rows=[[6, 4, 3], [6, 7, 5]], target=[0, 1])
    failure = dict(id="old", status="refuted", expected=0, actual=4, event="x", group="X",
                   inputs=[6, 4], sequence=8, member=2)
    current = dict(old, parent="rule", method=None, id="new", ports=[1, 2], events=["a", "b", "x"],
                   groups=["A", "B", "X"], sequence=8, rows=old["rows"]+[[6, 4, 7]], target=[0, 1, 4])
    return old, current, failure


def later():
    call = dict(id="new", purpose="calculation", members=[2], inputs=[6, 4, 7], expected=4)
    return (dict(sequence=12, command=[2, -1, -1]), dict(group="Y", event="y"), call,
            dict(id="new", purpose="calculation", members=[2], actual=4, expected=4, status="supported"))


class CorrectedPayments(TestCase):
    def test_real_conflict_and_minimal_loss(self):
        old, current, failure = source()
        result = dropped_input(old, current, failure, 2)
        self.assertEqual((result["events"], result["answers"], result["added"]), (["a", "x"], [0, 4], [2]))
        self.assertIsNone(result["replacement_method"])
        for variation in (dict(members=[3]), dict(binding="z"), dict(ports=[2]), dict(target=[0, 1, 0]),
                          dict(groups=["A", "A", "X"]), dict(rows=old["rows"]+[[6, 4, 3]])):
            with self.assertRaises(ValueError):
                dropped_input(old, dict(current, **variation), failure, 2)
        with self.assertRaises(ValueError):
            dropped_input(old, current, dict(failure, expected=3), 2)

    def test_concrete_ancestors_are_repairable_only_from_version_four(self):
        old, current, failure = source()
        old.update(method=None, definition=None, program=[[1, 2]])
        current.update(parent=None, failure=dict(parent=None, program=old["program"], ports=old["ports"]))
        for version in (1, 2, 3):
            with self.assertRaises(ValueError):
                dropped_input(old, current, failure, 2, version=version)
        result = dropped_input(old, current, failure, 2, version=4)
        self.assertIsNone(result["method"])
        self.assertEqual(result["answers"], [0, 4])
        self.assertEqual(dropped_input(old, dict(current, method="new"), failure, 2, version=4)[
            "replacement_method"], "new")
        for change in (dict(parent="real"), dict(failure=None), dict(failure=dict(current["failure"], parent="x")),
                       dict(failure=dict(current["failure"], program=[])),
                       dict(failure=dict(current["failure"], ports=[2]))):
            with self.assertRaises(ValueError):
                dropped_input(old, dict(current, **change), failure, 2, version=4)
        for change in (dict(definition="named"), dict(method="")):
            with self.assertRaises(ValueError):
                dropped_input(dict(old, **change), current, failure, 2, version=4)

    def test_later_feedback_and_changed_context(self):
        witness = dropped_input(*source(), 2)
        plan, paid, call, use = later()
        self.assertEqual(repayment(witness, plan, paid, call, use)["avoided"], 1)
        self.assertIsNone(repayment(witness, plan, paid, dict(call, inputs=[6, 7, 5]), use)["avoided"])
        self.assertEqual(repayment(witness, plan, paid, call, dict(use, actual=0, status="refuted"))["avoided"], -1)
        for i, item in ((0, dict(sequence=8)), (1, dict(group="X")), (1, dict(event="x")),
                        (2, dict(members=[1])), (3, dict(actual=None)), (3, dict(id="old")),
                        (2, dict(purpose="other")), (3, dict(status="unknown"))):
            args = list(later())
            args[i].update(item)
            with self.assertRaises(ValueError):
                repayment(witness, *args)

    def test_a_refuted_method_is_not_a_new_generation(self):
        rev = Revisions("game", 2)
        metrics = Counter()
        failure = False
        for args, (plan, paid) in episode():
            rev.history.observe(args, plan, paid)
            if any(item.get("failure") for item in paid["repairs"]):
                with self.assertRaisesRegex(ValueError, "withdrawal"):
                    rev.follow(plan, dict(paid, withdrawn=[]))
                failure = True
            rev.follow(plan, paid)
            metrics.update(rev.history.metrics-metrics)
        self.assertTrue(failure)
        rev.windows = [metrics]
        result = rev.report()
        self.assertGreater(result["repayments"]["repairs"], 0)
        self.assertEqual(result["repayments"]["used"], 0)
        ledger = Measurements()
        summarize({"game": result}, ledger)
        self.assertNotIn(("学习规则", "属性生成"), ledger.feedback)
        rev.windows.clear()
        with self.assertRaises(ValueError):
            rev.report()

    def test_later_sensor_can_extend_but_not_rewrite_a_source(self):
        old, current, failure = source()
        current.update(sensors=[8], rows=[[*r, i] for i, r in enumerate(current["rows"])])
        self.assertEqual(dropped_input(old, current, failure, 2)["added"], [2])
        current["rows"][0][0] += 1
        with self.assertRaisesRegex(ValueError, "changed inputs"):
            dropped_input(old, current, failure, 2)

    def test_delayed_repair_must_reopen_the_exact_retired_member(self):
        state = Revisions("name", 2)
        old, current, failure = source()
        current.update(sequence=11, failure=dict(event="x"))
        state.history.proofs.readers.update(old=old, new=current)
        state.history.proofs.resolve_failure = lambda row, site: failure
        record = dict(event="x", uses=[], repairs=[], withdrawn=[dict(id="old", cause="refutation", members=[2])])
        state.follow(dict(calls=[]), record)
        new = dict(event="new-observation", uses=[], repairs=[current], withdrawn=[])
        for records in ([], [dict(reader="someone", status="constructed")], [dict(reader="new", status="missing")]):
            with self.assertRaisesRegex(ValueError, "withdrawal"):
                state.follow(dict(calls=[]), dict(new, reopened=records))
        state.follow(dict(calls=[]), dict(new, reopened=[dict(reader="new", status="constructed")]))
        self.assertEqual(state.pending["new", 2]["failure"], "x")

    def test_ordinal_must_include_every_issued_command(self):
        state = Revisions("name", 2)
        args, (plan, paid) = next(episode())
        with self.assertRaisesRegex(ValueError, "repeated payment"):
            state.observe(2, args, plan, paid)
        state.observe(1, args, plan, paid)
        with self.assertRaisesRegex(ValueError, "repeated payment"):
            state.observe(1, args, plan, paid)
        self.assertEqual(len(state.report()["comparisons_by_window"]), 1)

    def test_first_answer_only_and_unissued_not_credited(self):
        rev = Revisions("a", 2)
        witness = dropped_input(*source(), 2)
        rev.pending["new", 2] = witness
        rev.counts["repairs"] = 1
        plan, paid, call, use = later()
        plan.update(calls=[call])
        paid.update(uses=[use], repairs=[], withdrawn=[])
        rev.follow(plan, dict(paid, uses=[dict(use, actual=None, status="unknown")]))
        rev.follow(plan, paid)
        rev.follow(plan, paid)
        self.assertEqual((rev.counts["unanswered_invocations"], rev.counts["used"], rev.counts["improved"]), (1, 1, 1))
        report = rev.report()
        other = deepcopy(report)
        other["comparisons"].update(live_supported=4, direct_supported=1)
        ledger = Measurements()
        full = summarize({"a": report, "b": other}, ledger)
        self.assertEqual(full["omitted"], "b")
        self.assertEqual(ledger.feedback["学习规则", "属性生成"]["status"], "equivalent")
        self.assertIsNone(full["counterfactual_game_outcome"])
