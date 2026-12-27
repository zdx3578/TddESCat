from copy import deepcopy
import unittest

from scripts.v14_public_validation import checked_window_request_feedback
from scripts.v21_operator_monitor import OperatorMonitorAudit, calibration, feedback, judge


def observations():
    rows = []
    old = dict(frame=[[[0]]])
    for i, value in enumerate([1, 1, 0, 0, 1]):
        current = dict(frame=[[[value]]])
        if i == 3:
            current["frame"].insert(0, [[1]])
        event = dict(event_id=str(i+1), before_ref=str(i))
        changed = (old["frame"][-1] != current["frame"][-1])
        prediction = dict(before=event["before_ref"], command=[6, i, i], status="forecast",
                          parts=[dict(kind="clock", writes=[1] if changed else [])])
        result = dict(status="supported", event=event["event_id"], changed=int(changed))
        if i == 4:
            result.update(status="boundary", changed=None)
        frozen = judge(rows, prediction)
        actual = feedback(frozen, result, old, current)
        yield (dict(operator_monitor_version=1, response_operator_version=9),
               dict(response_operator=prediction, operator_judgment=frozen),
               dict(response_operator=result, operator_judgment=actual), event, old, current, True)
        rows.append(actual)
        old = current


class OperatorMonitor(unittest.TestCase):
    def test_aligned_losses_cold_start_and_boundaries(self):
        monitor = OperatorMonitorAudit()
        trials = list(observations())
        for sample in trials:
            monitor.verify(*sample)
        records = [r[2]["operator_judgment"] for r in trials]
        self.assertIsNone(records[0]["history_loss"])
        self.assertIsNone(records[1]["conditioned_loss"])
        self.assertEqual(records[2]["conditioned_loss"], dict(numerator=0, denominator=1))
        self.assertEqual(records[2]["history_loss"], dict(numerator=1, denominator=4))
        self.assertFalse(records[3]["quiet"])
        self.assertIsNone(records[4]["changed"])
        self.assertFalse(monitor.rows)
        data = calibration(records)
        self.assertEqual((data["issued"], data["paired"], data["observed"]), (5, 2, 4))
        self.assertAlmostEqual(data["public_brier"], (1/4+4/9)/2)
        self.assertEqual(data["conditioned_brier"], 0)
        self.assertIsNone(calibration(records[:2])["conditioned_brier"])

    def test_reject_later_observation_relabel_and_ablation(self):
        trials = list(observations())
        for mutate in (
            lambda s: s[0].update(operator_monitor_version=True),
            lambda s: s[1].pop("operator_judgment"),
            lambda s: s[1]["operator_judgment"]["conditioned"].update(observations=2),
            lambda s: s[2]["operator_judgment"].update(quiet=False),
            lambda s: s[2]["operator_judgment"]["history_loss"].update(numerator=0),
        ):
            monitor = OperatorMonitorAudit()
            for sample in trials[:2]:
                monitor.verify(*sample)
            third = deepcopy(trials[2])
            mutate(third)
            with self.assertRaises(ValueError):
                monitor.verify(*third)

    def test_sealed_feedback_keeps_the_real_comparison(self):
        judgment = list(observations())[2][2]["operator_judgment"]
        outcome = dict(id="a", status="preserved", predicted=True, changed=True, source_outside=False)
        pair = dict(version=1, baseline=dict(action=[3, -1, -1]), selected=dict(action=[2, -1, -1]),
                    feedback=outcome, unissued_outcome=None)
        check = dict(operator_judgment=judgment, window_preservation_feedback=outcome, preservation_comparison=pair)
        proof = dict(window_request_feedback=dict(version=3, history=None, construction=None,
                                                  preservation=pair, operator=judgment))
        checked_window_request_feedback(check, proof)
        for mutate in (lambda p: p.clear(),
                       lambda p: p["window_request_feedback"]["operator"].update(quiet=1),
                       lambda p: p["window_request_feedback"]["preservation"].update(unissued_outcome="won"),
                       lambda p: p["window_request_feedback"]["preservation"]["feedback"].update(source_outside=True)):
            altered = deepcopy(proof)
            mutate(altered)
            with self.assertRaises(ValueError):
                checked_window_request_feedback(check, altered)

    def test_paid_comparison_keeps_control_and_abstains_for_unissued_action(self):
        from scripts.v21_operator_monitor import probe, reopen

        trials = list(observations())
        rows = [r[2]["operator_judgment"] for r in trials[:2]]
        click = dict(question="click", action=dict(id=6, x=2, y=2), source="intervention",
                     control=False, reason="probe_visible_object")
        other = dict(question="other", action=dict(id=2), source="intervention",
                     control=False, reason="sample_action_alternative")
        other["operator_probe"] = probe(rows, "2", other)
        for old in ([rows[0]], [dict(rows[0], quiet=False), rows[1]],
                    [dict(rows[0], event="stale"), rows[1]], [dict(rows[0], command=rows[1]["command"]), rows[1]]):
            self.assertIsNone(probe(old, "2", other))
        self.assertIsNone(probe(rows, "2", dict(other, control=True)))
        trial = dict(changed_command=True, changed_question=True, reopened=["other"],
                     without=dict(action=click["action"], question="click"))
        arb = dict(service_vote_version=1, action_comparison_version=3, candidates=[click, other], choice=other,
                   comparison=dict(operator_experiment=trial))
        self.assertEqual(reopen(arb, arb["candidates"], {"click"}, [], True), ["other"])
        from scripts.v21_reopening import checked_release

        wait = dict(window_history_routing_version=3, window_history_wait=dict(id="w", reason="no_history_start"))
        queued = dict(arb, **wait, history_release=dict(request="w", prior=["click"], added=["other"],
                                                      selected=True, allowed=True, channel="operator"))
        self.assertEqual(reopen(queued, arb["candidates"], {"click"}, [], True), ["other"])
        checked_release(queued, {"click"}, [], True, [], [], ["other"])
        for protected in (dict(window_history_routing_version=2), dict(history_starts=["p"]),
                          dict(history_continuations=["p"]), dict(window_history_review={"a": 1}),
                          dict(branch_continuations=["p"]), dict(window_history_wait={"reason": "committed_control"})):
            self.assertEqual(reopen(queued | protected, arb["candidates"], {"click"}, [], True), [])
        for invalid in (dict(history_release=None), dict(choice=click), dict(window_history_routing_version=1),
                        dict(history_release=dict(queued["history_release"], prior=["other"]))):
            with self.assertRaises(ValueError):
                checked_release(queued | invalid, {"click"}, [], True, [], [], ["other"])
        for protected in ({"window_history_wait": {"reason": "continuing_history"}},
                          {"branch_continuations": ["q"]}, {"service_vote_version": 0}):
            self.assertEqual(reopen(arb | protected, arb["candidates"], {"click"}, [], True), [])
        for guard in (dict(control=True), dict(slot_probes=[]), dict(pulse_probe={}), dict(source="base")):
            self.assertEqual(reopen(arb, [click | guard, other], {"click"}, [], True), [])
        session, dec, check, event, prior, response, _ = trials[2]
        baseline = dec["response_operator"]
        selected = dict(before="2", command=[2, -1, -1], status="unseen", parts=[])
        frozen = dict(judge(rows, selected), without=judge(rows, baseline),
                      without_operator=baseline, unissued_outcome=None)
        dec.update(task_arbitration=arb, response_operator=selected, operator_judgment=frozen)
        event["action"] = other["action"]
        check["response_operator"]["status"] = "abstained"
        check["operator_judgment"] = feedback(frozen, check["response_operator"], prior, response)
        session["response_operator_version"] = 10
        args = session, dec, check, event, prior, response, True, baseline

        def verified(sample):
            audit = OperatorMonitorAudit()
            for original in trials[:2]:
                audit.verify(*original)
            audit.verify(*sample)
            return audit

        actual = verified(args)
        self.assertEqual(len(actual.rows), 3)
        self.assertIsNone(actual.rows[-1]["history_loss"])
        for mutate in (lambda a: a[0].update(response_operator_version=9),
                       lambda a: a[1]["operator_judgment"].update(unissued_outcome="success"),
                       lambda a: a[1]["operator_judgment"]["without"].update(signal="other"),
                       lambda a: a[1]["task_arbitration"]["choice"]["operator_probe"].update(history={}),
                       lambda a: a[1]["task_arbitration"]["choice"].pop("operator_probe"),
                       lambda a: a[1]["task_arbitration"]["choice"]["operator_probe"]["source"][0].update(edits=0),
                       lambda a: a[1]["task_arbitration"]["comparison"]["operator_experiment"].update(reopened=[])):
            altered = deepcopy(args)
            mutate(altered)
            with self.assertRaises(ValueError):
                verified(altered)


class ContrastReview(unittest.TestCase):
    def test_clock_and_overlap_subtraction_retains_real_extra_edits(self):
        from scripts.v21_operator_monitor import contrast, contrasts
        from scripts.v21_response_operator import Screen

        screens = [Screen([[2]*(9-i)+[4]*(i+1), [0]*10, [int(i >= 2)]+[0]*9]) for i in range(5)]
        rows = [(str(i), [i, -1, -1], screens[i-1], screens[i]) for i in range(1, 5)]
        trace = contrasts(rows, screens[-1])
        paid = dict(observations=1)
        self.assertEqual(contrast(trace, 1, paid)["reason"], "no_observed_contrast")
        self.assertFalse(contrast(trace, 1, paid)["eligible"])
        self.assertEqual(contrast((rows, trace[1]*2), 2, paid)["witness"],
                         dict(event="2", residual=1, extra=0))
        self.assertEqual(contrast((rows[1:], trace[1]), 1, paid)["reason"], "incomplete_prefix")
        self.assertTrue(contrast(trace, 5, None)["eligible"])
        screens[1].phases = [dict(changes=2), dict(changes=1)]
        self.assertEqual(contrast(trace, 1, paid)["witness"], dict(event="1", residual=0, extra=2))
        screens[1].phases = None
        shorter = [dict(c, loss=c["loss"][1:]) for c in trace[1]]
        self.assertEqual(contrast((rows, shorter), 1, paid)["witness"]["residual"], 1)

    def test_silent_alternative_has_no_special_priority(self):
        from scripts.v21_operator_monitor import probe, reopen

        rows = [dict(command=[1, -1, -1], changed=False)]
        for i in (1, 2):
            rows.append(dict(before=str(i-1), event=str(i), command=[6, i, 4], edits=0,
                             signal="clock_held", quiet=True))
        click = dict(action=dict(id=6), question="click", source="intervention",
                     reason="probe_visible_object", control=False)
        p = dict(click, action=dict(id=1), question="other", reason="sample_action_alternative")
        arb = dict(service_vote_version=1, action_comparison_version=3)
        p["operator_probe"] = probe(rows, "2", p)
        self.assertEqual(reopen(arb, [p, click], {"click"}, [], True), ["other"])
        p["operator_probe"] = probe(rows, "2", p, context=lambda: ([], []))
        self.assertEqual(reopen(arb, [p, click], {"click"}, [], True), [])
        self.assertEqual(p["operator_probe"]["contrast"]["reason"], "incomplete_prefix")

    def test_previous_commands_share_just_one_unissued_prediction(self):
        from scripts.v21_operator_monitor import review_forecasts
        from scripts.v21_response_operator import Screen, forecast

        screen = Screen([[0]*8 for _ in range(8)])
        original = dict(action=dict(id=6, x=1, y=2), question="old")
        selected = dict(action=dict(id=6, x=3, y=4), question="new")
        history = dict(original=original, selected=selected)
        plan = dict(without=original, changed_command=True, changed_question=True)
        arb = dict(choice=selected, comparison=dict(permutation_experiment=plan), window_history_review=history)
        prediction = forecast([], "p", screen, (6, 3, 4), version=18)
        report = review_forecasts([], arb, prediction, ([], screen))
        self.assertEqual([r["slot"] for r in report["decisions"]], [1, 1])
        old, = report["alternatives"]
        self.assertEqual(old["prediction"], forecast([], "p", screen, (6, 1, 2), version=18))
        self.assertIsNone(old["unissued_outcome"])
        same = dict(without=dict(selected, question="prior"), changed_command=False, changed_question=True)
        arb = dict(choice=selected, comparison=dict(pulse_experiment=same))
        report = review_forecasts([], arb, prediction, ([], screen))
        self.assertEqual(report["decisions"][0]["slot"], 0)
        self.assertEqual(report["alternatives"], [])
        with self.assertRaises(ValueError):
            review_forecasts([], dict(arb, window_history_review=dict(original=selected, selected=selected)),
                             prediction, ([], screen))
        same["changed_command"] = True
        with self.assertRaises(ValueError):
            review_forecasts([], arb, prediction, ([], screen))

    def test_window_request_consumes_original_branch_without_unissued_reward(self):
        from scripts.v21_operator_monitor import request_comparisons
        before = "prior"
        request = dict(id="h", owner="history", window="w", source=[dict(events=["a", "b"]), dict(events=["c", before])])
        old = dict(action=dict(id=6, x=0, y=0), question="old")
        new = dict(action=dict(id=6, x=1, y=1), question="new")
        view = dict(request=request, original=old, selected=new)
        build = dict(id="b", window="w", owner="construction", source=dict(events=["a", "a", "d"]),
                     question="y", catalog="f")
        decision = dict(task_arbitration=dict(window_history_review=view), window_construction_request=build)
        origin = dict(command=[6, 0, 0], before=before, signal="held", history=None, conditioned=None)
        row = dict(judgment=origin, unissued_outcome=None)
        decisions = [dict(cause="window_history_review", slot=1, question="old", selected="new")]
        judgment = dict(origin, event="e", command=[6, 1, 1], signal="unseen", changed=False, status="abstained",
                        edits=12, history_loss=None, conditioned_loss=None,
                        reviews=dict(decisions=decisions, alternatives=[row]))
        answer = dict(id="h", window="w", context="c", receipt="r", status="same_public_response")
        constructed = dict(id="b", window="w", status="construction_slice_reordered", question="y", catalog="f",
                           candidates=["x", "y"], original="x", selected="y", constructed_in_intervention=4)
        check = dict(operator_judgment=judgment, event_ref="e",
                     window_history_feedback=answer, window_construction_feedback=constructed)
        pairs = request_comparisons(decision, check, judgment)
        self.assertFalse(pairs["history"]["before_outside"])
        self.assertEqual(pairs["history"]["consequence"]["edits"], 12)
        self.assertEqual(pairs["construction"]["sources"], ["a", "d"])
        self.assertEqual(pairs["construction"]["rank"], 2)
        self.assertIsNone(pairs["construction"]["attributed_to_slice"])
        summary = dict(version=4, history=dict(id="h", status=answer["status"]), operator=judgment,
                       construction=dict(id="b", status=constructed["status"]), comparisons=pairs, preservation=None)
        proof = dict(window_request_feedback=summary)
        check["window_comparisons"] = pairs
        checked_window_request_feedback(check, proof)
        from scripts.v22_window_effects import change
        decision["action"] = new["action"]
        seen = dict(event="e", before=before, verdict="L", action=new["action"])

        def compare(offer, evidence):
            pair = evidence["window_comparisons"][offer["owner"]]
            record = {k: pair[k] for k in ("id", "owner", "window", "status", "event")}
            return change(offer, dict(record, proof="receipt", comparison=pair, verdict="L"), seen, evidence, decision)

        self.assertEqual(compare(build, check)["effect"], "computation")
        self.assertEqual(compare(request, check)["effect"], "command")
        for patch in (dict(selected="x"), dict(candidates=["y", "x"]), dict(candidates=["x", "x", "y"])):
            altered = dict(check, window_construction_feedback=dict(constructed, **patch))
            altered["window_comparisons"] = request_comparisons(decision, altered, judgment)
            with self.assertRaises(ValueError):
                compare(build, altered)
        unchanged = dict(constructed, candidates=["y", "x"], original="y", status="ordinary_slice_already_due")
        same = dict(check, window_construction_feedback=unchanged)
        same["window_comparisons"] = request_comparisons(decision, same, judgment)
        self.assertEqual(compare(build, same)["effect"], "unchanged")
        for poison in (lambda p: p["construction"].update(attributed_to_slice=4),
                       lambda p: p["history"].update(unissued_outcome=1),
                       lambda p: p.pop("history")):
            malformed = deepcopy(pairs)
            poison(malformed)
            with self.assertRaises(ValueError):
                checked_window_request_feedback(dict(check, window_comparisons=malformed),
                                                dict(window_request_feedback=dict(summary, comparisons=malformed)))
        row["unissued_outcome"] = "supported"
        with self.assertRaises(ValueError):
            request_comparisons(decision, check, judgment)
        row["unissued_outcome"] = None
        request["source"][0]["events"].append("e")
        with self.assertRaises(ValueError):
            request_comparisons(decision, check, judgment)
