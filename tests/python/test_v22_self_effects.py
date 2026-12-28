"""Counterexamples for prospective error prediction, temporal order and reuse."""
from collections import Counter
from copy import deepcopy
import unittest

from scripts.v22_health import identity
from scripts.v22_live_health import self_alerts
from scripts.v22_self_effects import (application, available, batch, fit, grade, measurements, scope,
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
