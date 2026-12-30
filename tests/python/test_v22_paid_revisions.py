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
        for version in (5, 6, 7, 8):
            self.assertEqual(dropped_input(old, current, failure, 2, version=version), result)
        for version in (None, 6.0, True, 7.0, 8.0, 9):
            with self.assertRaises(ValueError):
                dropped_input(old, current, failure, 2, version=version)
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
        self.assertEqual(ledger.feedback["学习规则", "属性生成"]["status"], "partial")
        self.assertIsNone(full["counterfactual_game_outcome"])


class RemovalOfFailure(TestCase):
    @staticmethod
    def replay(seed, steps=30, version=4):
        from random import Random
        from scripts.v22_generated_methods import MethodReview
        rng = Random(seed)
        ledger, audit = MethodReview(version), Revisions("new", version)
        frame = [[0, 0, 0]]
        for i in range(1, steps+1):
            after = [[rng.randrange(2) for _ in range(3)]]
            args = (i, str(i-1), str(i), str(i), [rng.randrange(1, 4), -1, -1], frame, [after], True)
            plan, paid = ledger.simulate(*args)
            sealed = deepcopy((plan, paid))
            audit.observe(i, args, plan, paid)
            assert (plan, paid) == sealed
            frame = after
        return audit

    def test_ordered_ledger_keeps_ordinary_receipts_separate(self):
        earlier = self.replay(0).report()
        updated = self.replay(0, version=7).report()
        self.assertGreater(updated["repayments"]["used"], 0)
        self.assertEqual(earlier["repayments"], updated["repayments"])
        self.assertNotIn("order_revisions", earlier)
        self.assertEqual(updated["order_revisions"]["counts"]["events"], 30)
        self.assertEqual(updated["order_revisions"]["chains"], [])
        self.assertNotIn("used", updated["order_revisions"]["counts"])

    def test_one_reader_at_one_event_keeps_the_original_withdrawal(self):
        state = Revisions("demo", 2)
        for i, (args, (plan, paid)) in enumerate(episode(), 1):
            state.observe(i, args, plan, paid)
        result = state.report()["notifications"]
        self.assertEqual(result["counts"]["blocked"], 1)
        original, = result["experiments"]
        self.assertEqual(original["sequence"], 16)
        self.assertEqual(original["reader"], original["withdrawn"]["id"])
        self.assertEqual(original["withdrawn"]["cause"], "refutation")
        self.assertTrue(original["suppressed"])
        self.assertEqual(result["counts"].get("answered", 0), 0)
        self.assertGreater(result["counts"]["revised"], 0)
        self.assertEqual(result["counts"]["waiting"]+result["counts"]["retired"],
                         result["counts"]["revised"])

    def test_repair_reappears_only_on_a_different_payment(self):
        report = self.replay(0).report()
        controls = report["notifications"]
        count = controls["counts"]
        self.assertGreater(count["answered"], 0)
        self.assertEqual(count["answered"], count.get("answered_supported", 0)+count.get("answered_refuted", 0))
        for status in ("missing", "unknown", "different", "substitute", "competing"):
            selected = [v for t in controls["experiments"] for v in t["later"] if v["status"] == status]
            self.assertEqual(count.get(status+"_supported", 0), sum(v["actual"] == v["expected"] for v in selected))
            self.assertEqual(count.get(status+"_refuted", 0), sum(v["actual"] != v["expected"] for v in selected))
            self.assertEqual(count.get(status+"_prior_input", 0), sum(v["recovered"] for v in selected))
        self.assertEqual(count.get("alternative_supported", 0), sum(
            v["alternate"] == [v["actual"]] for t in controls["experiments"] for v in t["later"]))
        self.assertEqual(count["answered"], sum(count.get(k, 0) for k in
                                               ("missing", "unknown", "different", "substitute", "competing")))
        for row in controls["experiments"]:
            for answered in row["later"]:
                self.assertGreater(answered["sequence"], row["sequence"])
                self.assertNotEqual(answered["group"], row["confirmation"])
                self.assertIn(answered["member"], row["withdrawn"]["members"])
                self.assertNotEqual(answered["reader"], row["reader"])
        ledger = Measurements()
        total = summarize({"new": report}, ledger)
        self.assertEqual(total["all"]["notifications"], count)
        self.assertGreater(count["missing"]+count["different"], 0)
        self.assertEqual(ledger.feedback["学习规则", "属性生成"]["status"], "equivalent")

    def test_only_the_suppressed_reader_and_member_can_prove_feedback(self):
        from scripts.v22_feedback_removal import linked_notice
        report = self.replay(0).report()
        trials = report["notifications"]["experiments"]
        paid = next(v for v in report["examples"].values() if v.get("notification") in ("missing", "different"))
        evidence = linked_notice(paid, trials)
        self.assertTrue(evidence["suppressed"])
        self.assertEqual(evidence["payment"]["reader"], paid["reader"])
        self.assertEqual(evidence["reader"], paid["original"])
        for update in (dict(event=paid["failure"]), dict(member=1000), dict(original=paid["reader"]),
                       dict(binding="fake"), dict(notification="substitute"), dict(sequence=paid["released"])):
            with self.assertRaises(ValueError):
                linked_notice(dict(paid, **update), trials)
        with self.assertRaises(ValueError):
            linked_notice(paid, trials+trials)
        with self.assertRaises(ValueError):
            linked_notice(paid, [dict(t, suppressed=0) for t in trials])

    def test_no_credit_for_substitution_or_unpaid_forecast(self):
        from scripts.v22_feedback_removal import contrast
        fact = dict(expected=2, actual=2)
        self.assertEqual(contrast(fact, None, False), "missing")
        self.assertEqual(contrast(fact, None, True), "unknown")
        self.assertEqual(contrast(fact, ({2}, 2), True), "substitute")
        self.assertEqual(contrast(fact, ({3}, 2), True), "different")
        self.assertEqual(contrast(fact, ({2, 3}, 2), True), "competing")
        for other in (({2}, 1), (set(), 2)):
            with self.assertRaises(ValueError):
                contrast(fact, other, True)
        with self.assertRaises(ValueError):
            contrast(fact, ({2}, 2), False)

    def test_a_forged_first_notification_must_not_start_an_experiment(self):
        for change in ("withdrawn", "uses"):
            audit = Revisions("demo", 2)
            for i, (args, (plan, paid)) in enumerate(episode(), 1):
                if i != 16:
                    audit.observe(i, args, plan, paid)
                else:
                    with self.assertRaises(ValueError):
                        audit.observe(i, args, plan, dict(paid, **{change: []}))
                    break
