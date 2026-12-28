"""Scope and measurement invariants at the handoff to the full collector."""
from collections import Counter
from copy import deepcopy
import json
import unittest

from scripts.v22_effect_metrics import EXTENSIONS, FEEDBACK, SOURCES
from scripts.v22_health import rate
from scripts.v22_health_catalog import CONFIG, bind, catalog, coverage, live_rates
from scripts.v22_settled_effects import EVENT_STREAMS, attempt, batch, diagnostic, goal_totals, reviewed, score


def sample():
    report = dict(game="g", actions=2, chain="chain")
    events = [dict(event=f"e{i}", before=f"e{i-1}", command=f"c{i}", step=i, action=[6, i, 1],
                   sequence=i+2, decision=f"d{i}", boundary="continuous", group=f"g{i}",
                   response=f"r{i}", root=f"root{i}", prefix=f"prefix{i}", checkpoint=f"v{i}", segment=1)
              for i in (1, 2)]
    reset = dict(event="e0", step=0, action=[0, -1, -1], command="c0", before=None, response="r0",
                 segment=1, boundary="reset")
    for name, group in SOURCES.items():
        if name == "feedback_effects":
            continue
        part = dict(game="g", last_prefix="p", actions=2, version=1, tasks={})
        for task, rates in group.items():
            item = dict(counts={}, rates=score(rates, {}))
            if name in EVENT_STREAMS:
                item["events"] = deepcopy([reset, *events] if name == "rewrite_effects" else events)
            elif name in EXTENSIONS:
                item.update(events=[events[0].copy()])
                part["steps"] = deepcopy(events)
            elif name == "reading_effects":
                item.update(events=[events[1].copy()])
            elif name == "proof_effects":
                item.update(rows=[events[0].copy()])
            elif name == "goal_effects":
                item.update(events=[dict(row, counts={}) for row in events])
            part["tasks"][task] = item
        report[name] = part
    report["evidence"]["events"] = [reset.copy()]+deepcopy(events)
    report["proof_effects"]["steps"] = deepcopy(events)
    report["goal_effects"].update(receipts=deepcopy(events), revisions=[], control_gain=None, causal_authority=False)
    feedback = dict(game="g", ordinary=2, counts={k: {} for k in FEEDBACK},
                    tasks={k: dict(events=[events[0].copy()], rates=score(group, {})) for k, group in FEEDBACK.items()})
    return report, feedback


class Reconcile(unittest.TestCase):
    def test_all_new_sources_are_bound_and_unknown_stays_unknown(self):
        report, feedback = sample()
        result = reviewed(report, diagnostic(feedback, report))
        self.assertEqual(set(result), {m for group in SOURCES.values() for rates in group.values() for m in rates})
        self.assertTrue(all(v == rate(0, 0) for v in result.values()))
        tasks = coverage(live_rates(Counter()), {"reader_policy": 1}, expanded=True, reviewed=result)["tasks"]
        self.assertEqual(tasks["17"]["state"], "kernel_only")
        self.assertFalse(tasks["17"]["reconciled"])
        self.assertEqual(tasks["78"]["state"], "waiting")
        self.assertTrue(all(set(metrics) <= set(catalog()["tasks"][key]["reviewed"])
                            for group in SOURCES.values() for key, metrics in group.items()))
        self.assertFalse(attempt({}))
        with self.assertRaisesRegex(ValueError, "missing"):
            attempt({}, require_complete=True)
        self.assertRaises(ValueError, batch, [dict(health={})], formal=True)

    def test_unchanged_totals_cannot_join_different_public_events(self):
        for source, field in (("goal_effects", "receipts"), ("proof_effects", "steps")):
            for key in ("command", "prefix", "event", "decision", "before", "group", "boundary", "action"):
                report, _ = sample()
                report[source][field][1][key] = "other"
                self.assertRaises(ValueError, attempt, report)
        for group, task, kind in (("reading_effects", "08", "events"), ("proof_effects", "04", "rows"),
                                  ("goal_effects", "28", "events")):
            report, _ = sample()
            report[group]["tasks"][task][kind][0]["event"] = "other"
            self.assertRaises(ValueError, attempt, report)
        report, _ = sample()
        report["evidence"]["events"][2]["event"] = "e1"
        self.assertRaises(ValueError, attempt, report)

    def test_specialist_summaries_stay_on_the_exact_public_event(self):
        for name, topics in EXTENSIONS.items():
            with self.subTest(group=name):
                for field in ("event", "decision", "action", "segment"):
                    report, _ = sample()
                    if name in EVENT_STREAMS:
                        report[name]["tasks"][EVENT_STREAMS[name]]["events"][-1][field] = "foreign"
                    else:
                        report[name]["steps"][1][field] = "foreign"
                    self.assertRaises(ValueError, attempt, report)
                report, _ = sample()
                report[name]["tasks"][next(iter(topics))]["events"][0]["step"] = 2
                self.assertRaises(ValueError, attempt, report)

    def test_service_attempt_and_original_question_are_separate(self):
        report, feedback = sample()
        feedback["counts"]["30"].update(reissued=3, closed=0)
        feedback["tasks"]["30"]["rates"]["reissue_closed"] = rate(0, 3)
        linked = diagnostic(feedback, report)
        self.assertEqual(reviewed(report, linked)["reissue_closed"], rate(0, 3))
        self.assertRaises(ValueError, reviewed, report, dict(linked, chain="other"))
        altered = deepcopy(linked)
        altered["counts"]["30"]["closed"] = 1
        self.assertRaises(ValueError, reviewed, report, altered)
        feedback["tasks"]["30"]["events"][0]["command"] = "c2"
        self.assertRaises(ValueError, diagnostic, feedback, report)

    def test_issued_goals_recomputed_and_independent_contrasts_not_imputed(self):
        report, _ = sample()
        goals = report["goal_effects"]
        task = goals["tasks"]["28"]
        task["events"][0]["counts"] = dict(issued=1, compared=1, fulfilled=1)
        task["counts"].update(task["events"][0]["counts"])
        task["rates"]["joint_settlement"] = rate(1, 1)
        task["rates"]["joint_whole_command"] = rate(0, 1)
        self.assertEqual(goal_totals(goals)["28"]["issued"], 1)
        result = reviewed(report)
        self.assertEqual(result["joint_settlement"], rate(1, 1))
        self.assertEqual(result["early_distinct_control"], rate(0, 0))
        task["counts"]["fulfilled"] = 0
        self.assertRaises(ValueError, reviewed, report)
        self.assertRaises(ValueError, goal_totals, goals)
        with self.assertRaises(ValueError):
            score({"m": ("a", "b")}, {"a": True, "b": 1})

    def test_only_verified_reports_supply_settled_readings(self):
        report, _ = sample()
        del report["reading_effects"]
        self.assertRaisesRegex(ValueError, "partial", attempt, report)
        plan = json.loads((CONFIG/"v22_workplan.json").read_bytes())
        config = json.loads((CONFIG/"v22_health_metrics.json").read_bytes())
        config["effects"]["goal_effects"].remove("78")
        self.assertRaisesRegex(ValueError, "consumer", bind, plan, config)
