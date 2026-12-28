"""Counterexamples for prospective error prediction, temporal order and reuse."""
from collections import Counter
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from scripts.v21_generator_ledger import checkpoint_protocol
from scripts.v22_health import identity
from scripts.v22_live_health import self_alerts
from scripts.v22_self_effects import (Effects, application, available, batch, fit, grade, measurements, scope,
                                     summarize, training_slice, verify_window)


def prefix(values, width=5, *, votes=None):
    steps, model = [], None
    head = None
    for i, value in enumerate(values, 1):
        record = f"e{i}"
        group = (votes or {}).get(i, f"g{i}")
        earlier = dict(head=head, checkpoint=f"cut{i-1}", open_count=0, event=f"e{i-1}", sequence=i+1)
        personal = dict(action=[6, 2, 3], level=0, next_level=0, step=i, event=record, sequence=i+2, command=f"c{i}",
                        decision=f"d{i}", response=f"r{i}", before=earlier["event"], boundary="continuous", segment=1,
                        verdict="L", check=f"proof{i}", checkpoint=f"cut{i}", open_count=0, prior=earlier,
                        actual=value, group=group, work=None, isolated=False, publication=None, withdrawn=[],
                        generator="G" if model else None)
        status = available(personal, model, earlier, set(), personal["generator"])
        view = application(scope(personal, {}), earlier["checkpoint"], head, model, status)
        personal.update(used=view, assessment=grade(view, group, value))
        steps.append(personal)
        if i % width == 0:
            selected = training_slice(steps, i, width, set())
            name, head = f"w{i}", f"model{i}"
            model = fit("game", name, i, 2, 0, "G", selected)
            personal["publication"] = dict(model=model, invalid=[], parent="G", window=name, record=head)
        personal["head"] = head
    return steps


class SelfTests(unittest.TestCase):
    def test_missing_warning_is_not_a_free_correct_answer(self):
        rows = prefix([dict(ordered_path=False)]*5 + [dict(empty_expansion=True, ordered_path=True)])
        output = summarize("game", rows, 5)
        counts = output["counts"]
        self.assertEqual((counts["answers"], counts["opportunities"]), (1, 2))
        self.assertEqual(counts["missed"], 2)
        self.assertEqual(output["rates"]["self_forecast_waste_recall"]["rate"], 0)
        self.assertIsNone(output["rates"]["self_forecast_precision"]["rate"])
        self.assertEqual(output["first_error"]["step"], 6)

    def test_actual_hold_broken_even_if_final_change_prediction_is_right(self):
        ticket = dict(forecast=dict(edits=[[0, 0, 0, 3, 2], [0, 1, 0, 1, 4]]),
                      operational=dict(claims=[dict(kind="operational", targets=[[0,0,3,2],[1,0,1,1]])]))
        use = measurements(dict(frame=[[[3, 1]]]), dict(frame=[[[2, 4]]]), dict(adjacent_effect=ticket),
                           dict(boundary="continuous"), dict(tested=2, offered=0, probes=0),
                           dict(order=dict(status="unknown")))
        self.assertEqual(use, dict(bound_members=True, empty_expansion=True, wrong_write=False, missed_change=False))
        self.assertEqual(measurements(None,None,{},dict(boundary="reset"),None,None), {})

    def test_no_score_for_training_group_before_reuse(self):
        stream = prefix([dict(wrong_write=True)]*9, votes={6:"g2", 7:"g7", 8:"g7", 9:None})
        table = summarize("game", stream, 5)
        self.assertEqual(table["counts"]["true_alarm"], 1)
        self.assertEqual(table["pending"]["repeated_group/wrong_write"], 1)
        self.assertEqual(table["counts"]["alarms"], 1)

    def test_publication_requires_the_same_committed_generator(self):
        steps = prefix([dict(bound_members=i % 2 == 0) for i in range(6)])
        for key, value in (("parent","new"), ("window","other"), ("invalid",["e2"])):
            part = deepcopy(steps)
            part[4]["publication"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_window("game", part[4], part, 5)
        for index, key, value in ((4,"open_count",1),(5,"generator","new"),(5,"withdrawn",["g2"]),
                                  (5,"level",1),(5,"sequence",11),(5,"isolated", True)):
            part = deepcopy(steps)
            part[index][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                summarize("game", part, 5)
        steps[-1]["assessment"]["rows"][0]["outcome"] = "clear"
        with self.assertRaises(ValueError):
            summarize("game", steps, 5)

    def test_boundary_tie_mixed_groups_and_unknown(self):
        rows = prefix([dict(ordered_path=True), dict(ordered_path=True), dict(ordered_path=False),
                       {}, {}, dict(ordered_path=True)], votes={2:"g1"})
        model = rows[4]["publication"]["model"]
        self.assertIsNone(model["rules"][0]["warn"])
        self.assertEqual(model["groups"], ["g1", "g3"])
        example = rows[-1]
        self.assertEqual(available(example,model,dict(example["prior"],open_count=1),set(),"G"),"pending")
        self.assertEqual(available(example,model,example["prior"],{"e1"},"G"),"withdrawn")
        self.assertEqual(available(example,model,example["prior"],set(),"new"),"changed_generator")
        self.assertEqual(available(dict(example, level=2),model,example["prior"],set(),"G"),"changed_scope")
        self.assertEqual(summarize("game",rows,5)["counts"]["missed"],1)
        blank = summarize("game", prefix([{}]*9), 5)
        self.assertTrue(all(r["rate"] is None for r in blank["rates"].values()))

    def test_follow_failure_new_prediction_and_reopen(self):
        stream = prefix([dict(ordered_path=x) for x in [True]*5+[False]*6+[True]])
        output = summarize("game", stream[:10], 5)
        (fix,) = output["revisions"].values()
        self.assertEqual(fix["state"], "awaiting_independent_use")
        self.assertEqual(output["counts"]["false_alarm"], 5)
        self.assertEqual(output["counts"]["addressed"], 5)
        confirmed = summarize("game", stream[:11], 5)
        self.assertEqual(next(iter(confirmed["revisions"].values()))["state"],"verified")
        self.assertEqual(confirmed["counts"]["improved"], 1)
        failed = summarize("game", stream, 5)
        self.assertEqual(next(iter(failed["revisions"].values()))["state"],"reopened")
        self.assertIsNone(failed["control_gain"])
        self.assertIsNone(failed["object_repair"])

    def test_worsening_across_three_independent_windows(self):
        values = [False]*10 + [False]*4+[True]+[False]*3+[True]*2
        result = summarize("game",prefix([dict(missed_change=x) for x in values]),5)
        self.assertEqual(result["alerts"][-1]["windows"],[[16,20],[11,15],[6,10]])

    def test_live_feedback_does_not_preempt_receipt_review(self):
        last = prefix([dict(ordered_path=True)]*5+[dict(ordered_path=False)])[-1]
        decision = dict(self_application=last["used"], before_ref="e5", command_id="c6", action=dict(id=6))
        detail = dict(foundation=dict(order=dict(status="passed")))
        live = self_alerts(decision, detail, Counter(final_actual=1), "continuous")
        self.assertTrue(live["pending_lineage"])
        self.assertEqual(live["false"], ["ordered_path"])
        self.assertEqual(live["missed"], ["missed_change"])
        with self.assertRaises(ValueError):
            self_alerts(dict(decision,before_ref="later"),detail,Counter(),"continuous")

    def test_batch_keeps_action_and_impact_together(self):
        steps = prefix([dict(wrong_write=i < 6) for i in range(1,7)])
        actions = [dict(steps[0]["prior"],action=[0,-1,-1])] + deepcopy(steps)
        proof = dict(version=1,game="game", width=5, enabled=True, actions=6, steps=steps, last_prefix=identity(steps),
                     tasks={"65":summarize("game",steps,5)})
        row = dict(game="game",receipts=dict(game="game",last_prefix=proof["last_prefix"],actions=6),
                   health=dict(self_effects=proof, evidence=dict(events=actions,width=5)))
        self.assertEqual(batch([row])["tasks"]["65"]["counts"]["false_alarm"], 1)
        with self.assertRaises(ValueError):
            batch([row,row])
        for field in ("command","group","decision","event","response","checkpoint"):
            broken = deepcopy(row)
            broken["health"]["evidence"]["events"][-1][field] = "foreign"
            with self.subTest(field=field), self.assertRaises(ValueError):
                batch([broken])
        proof["tasks"]["65"]["counts"]["false_alarm"] = 0
        with self.assertRaises(ValueError):
            batch([row])


class WitnessTests(unittest.TestCase):
    def test_only_matching_registered_versions(self):
        keys = dict(preservation_feedback_version=1, method_pair_version=1, generator_lineage_version=1,
                    recursive_discovery_version=7, window_effect_reference_version=1)
        session = dict(keys, frozen=False, self_diagnosis_version=3, window_carry_version=3)
        run = dict(keys, track_source_prefix=True, enforce_ordinary_closure=True,
                   diagnosis_version=3, intervention=None, ticket=None, diagnosis_final=False)

        def version(data):
            with patch("scripts.v22_self_effects.read_public_file", return_value=(json.dumps(data).encode(),)):
                return Effects(None, 5).version

        checkpoint_protocol(run, session, {})
        self.assertEqual(version(session), 0)
        self.assertEqual(version(dict(session, frozen=True, self_forecast_version=0)), 0)
        for v in (1, 2):
            current = dict(session, self_forecast_version=v)
            self.assertEqual(version(current), v)
            issued = dict(run, self_forecast_version=v)
            checkpoint_protocol(issued, current, {})
            for other in (session, dict(current, self_forecast_version=3-v), dict(current, frozen=True)):
                with self.assertRaises(ValueError):
                    checkpoint_protocol(issued, other, {})
            with self.assertRaises(ValueError):
                checkpoint_protocol(run, current, {})
        for v in (0, True, 3, None):
            current = dict(session, self_forecast_version=v)
            with self.assertRaises(ValueError):
                checkpoint_protocol(dict(run, self_forecast_version=v), current, {})
            with self.assertRaises(ValueError):
                version(current)

    def test_previous_window_expiry_is_not_retroactive(self):
        steps = self.sample()
        model = steps[4]["publication"]["model"]
        row = dict(steps[5], step=11, sequence=13)
        self.assertEqual(available(row, model, row["prior"], set(), "G"), "expired")
        self.assertEqual(available(row, dict(model, version=1), row["prior"], set(), "G"), "read")

    @staticmethod
    def decision(empty=False):
        command = [6, 2, 3]
        operator = dict(before="e5", command=command, status="forecast", sources=["e1"], scope=[],
                        parts=[dict(kind="strip", writes=[[0, 0, 1, 2], [1, 0, 1, 2]])])
        endpoint = dict(command=command, edits=[] if empty else [[0, 1, 0, 1, 2]])
        return dict(before_ref="e5", command_id="c6", action=dict(id=6, x=2, y=3),
                    response_operator=operator, adjacent_effect=dict(before="e5", forecast=endpoint,
                        generation=dict(ordered=dict(windows=[[[1, 0, 1, 2]]]))))

    @staticmethod
    def sample():
        from scripts import v22_self_witnesses as w
        steps = prefix([dict(missed_change=i == 1 or i == 6) for i in range(1, 7)],
                       votes={i: f"e{i}" for i in range(1, 7)})
        origins, model = {}, None
        for s in steps:
            profile = w.frozen(WitnessTests.decision(empty=True)) if s["step"] in (1, 6) else []
            view = w.application(s["used"], profile, model, "G", origins, set())
            result = w.assessment(grade(view, s["group"], s["actual"]), view, s["actual"], s["event"], None)
            s.update(profile=profile, used=view, assessment=result, part_confirmed=None, generator="G")
            origins[s["event"]] = s["group"]
            if s["publication"]:
                model = w.publication(s["publication"]["model"], training_slice(steps, 5, 5, set()), "game", set())
                s["publication"]["model"] = model
        return steps

    def test_frozen_point_cannot_be_chosen_after_observation(self):
        from scripts import v22_self_witnesses as w
        d = self.decision()
        profile = w.frozen(d)
        self.assertEqual([x["task"] for x in profile], ["missed_change", "ordered_path"])
        self.assertEqual(profile[0]["point"], [0, 0, 1, 2])
        check = dict(response_operator=dict(event="e6", status="refuted", parts=[dict(correct=1)]))
        before = dict(frame=[[[1, 1]]])
        after = dict(frame=[[[1, 2]]])
        self.assertFalse(w.write_result(profile, d, check, "e6", before, after, True))
        check["response_operator"]["parts"][0]["correct"] = 2
        with self.assertRaises(ValueError):
            w.write_result(profile, d, check, "e6", before, after, True)
        self.assertIsNone(w.write_result(profile, d, check, "e6", before, after, False))
        d["adjacent_effect"]["generation"]["ordered"]["windows"].append([[0, 0, 1, 2]])
        self.assertEqual(len(w.frozen(d)), 1)
        d["response_operator"]["status"] = "partial"
        self.assertEqual(w.frozen(d), [])
        d["response_operator"].update(status="forecast", before="future")
        with self.assertRaises(ValueError):
            w.frozen(d)

    def test_only_prior_qualified_group_supplies_a_rule(self):
        steps = self.sample()
        table = summarize("game", steps, 5)
        comparison = table["counterfactual"]
        self.assertEqual(comparison["baseline"]["missed_change"]["missed"], 1)
        self.assertEqual(table["counts"]["missed"], 0)
        self.assertEqual(comparison["uses"][0]["parents"], ["e1"])
        self.assertIsNone(comparison["control_gain"])
        for change in (lambda rows: rows[-1]["used"]["candidates"][0].update(source="future"),
                       lambda rows: rows[-1]["used"]["baseline"][0].update(warn=True),
                       lambda rows: rows[-1].update(group="e1"),
                       lambda rows: rows[0]["assessment"]["trials"][0].update(support=False),
                       lambda rows: rows[4]["publication"]["model"]["challenges"][0].update(admitted=False),
                       lambda rows: rows[-1].update(withdrawn=["e1"]),
                       lambda rows: rows[-1]["used"].update(control=True),
                       lambda rows: rows[-1].pop("profile")):
            altered = deepcopy(steps)
            change(altered)
            with self.assertRaises(ValueError):
                summarize("game", altered, 5)

    def test_batch_reconstructs_both_increment_and_original(self):
        steps = self.sample()
        actions = [dict(steps[0]["prior"], action=[0, -1, -1])] + deepcopy(steps)
        proof = dict(version=1, forecast_version=2, game="game", width=5, enabled=True, actions=6,
                     steps=steps, last_prefix=identity(steps), tasks={"65":summarize("game", steps, 5)})
        row = dict(game="game", receipts=dict(game="game", last_prefix=proof["last_prefix"], actions=6),
                   health=dict(self_effects=proof, evidence=dict(events=actions, width=5)))
        self.assertEqual(batch([row])["tasks"]["65"]["counts"]["true_alarm"], 1)
        for change in (lambda x: x.update(forecast_version=1), lambda x: x.pop("forecast_version"),
                       lambda x: x.update(forecast_version=True), lambda x: x.update(forecast_version=3),
                       lambda x: x["tasks"]["65"]["counterfactual"]["baseline"]["missed_change"].update(missed=0),
                       lambda x: x["tasks"]["65"]["counterfactual"]["changes"]["missed_change"].update(hit=0)):
            altered = deepcopy(row)
            change(altered["health"]["self_effects"])
            with self.assertRaises(ValueError):
                batch([altered])

    def test_withdrawal_missing_sources_and_unrelated_failures(self):
        from scripts import v22_self_witnesses as w
        base = dict(rules=[], status="read", excluded=[], record="window")
        profile = w.frozen(self.decision())
        model = dict(challenges=[])
        def apply(origins, bad=()):
            return w.application(base, profile, model, "G", origins, set(bad))
        self.assertEqual(apply({})["candidates"][0]["status"], "unbound")
        self.assertEqual(apply({"e1": "a"}, ["a"])["candidates"][0]["status"], "withdrawn")
        trial = apply({"e1": "e1"})
        self.assertEqual(trial["candidates"][0]["status"], "probe")
        outcomes = dict(missed_change=True, ordered_path=True)
        for group in ("e1", None, "other"):
            result = w.assessment(grade(trial, group, outcomes), trial, outcomes, "e6", True)
            self.assertTrue(all(row["support"] is None for row in result["trials"]))
        result = w.assessment(grade(trial, "e6", outcomes), trial, outcomes, "e6", False)
        self.assertTrue(all(row["support"] is False for row in result["trials"]))
        template = dict(window="w1", segment=1, level=0, generator="G")
        sample = dict(event="e6", group="e6", assessment=result)
        lessons = w.publication(template, [sample], "game", set())
        self.assertTrue(all(not c["admitted"] for c in lessons["challenges"]))
        self.assertFalse(w.publication(template, [sample], "game", {"e1"})["challenges"])
        self.assertFalse(w.publication(dict(template, generator="other"), [sample], "game", set())["challenges"])
        with self.assertRaises(ValueError):
            w.publication(template, [sample, sample], "game", set())

    def test_live_version_is_bound_and_old_application_unchanged(self):
        data = self.sample()[-1]
        d = dict(self.decision(empty=True), self_application=data["used"])
        result = self_alerts(d, dict(foundation=dict(order=dict(status="unknown"))), Counter(final_actual=1),
                             "continuous")
        self.assertEqual(result["alarms"], ["missed_change"])
        for invalid in (0, 3, True):
            d["self_application"]["version"] = invalid
            with self.assertRaises(ValueError):
                self_alerts(d, {}, Counter(), "reset")
