"""Contract completeness, honest missing denominators and attribution on historical public plans."""
from collections import Counter
from copy import deepcopy
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from scripts.v22_health_catalog import (CONFIG, bind, capture_native, catalog, coverage, live_rates, verify_native)
from scripts.v22_live_health import review_growth, revisit_failures
from scripts.v22_step_readings import assess_plan, menu_reading, revisit_programs


class HealthCatalogTests(unittest.TestCase):
    def test_observer_runs_from_checkout_without_pythonpath(self):
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        with TemporaryDirectory() as folder:
            snapshot = Path(folder)/"latest.json"
            snapshot.write_text(json.dumps(dict(status="monitor_gap", sequence=12, reason="lost")))
            run = subprocess.run([sys.executable, "-B", "-m", "scripts.v22_health_watch", str(snapshot),
                                  "--task", "28"], cwd=CONFIG.parent, env=env, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("监控中断，最后确认 12，lost", run.stdout)

    def test_size_and_outcome_decline_with_missing_and_unequal_denominators(self):
        history = []
        for step in range(1, 16):
            window = (step-1)//5
            history.append((step, dict(operators=[10+window, 3+window, 3+2*window],
                                       methods=[None if step == 8 else step, 0, 1],
                                       dimensions=[step, 0, int(step <= 10)])))
        result = review_growth(history, 5)
        self.assertEqual(result["operators"]["status"], "lower_twice")
        self.assertEqual(result["operators"]["windows"][0]["trials"], 35)
        self.assertEqual(result["methods"]["status"], "insufficient")
        self.assertEqual(result["dimensions"]["status"], "lost_observations")
        self.assertIsNone(result["dimensions"]["windows"][0]["rate"])

    def test_unrelated_success_cannot_close_binding_or_law(self):
        pending, counts = {}, Counter()
        broken = dict(kind="operational", law="specific", origin=[2, 5], hit=False)
        entry = dict(programs=[], claims=[broken])
        first, = revisit_failures(pending, entry, counts, 2)
        separate = dict(entry, claims=[dict(broken, hit=True, origin=[7, 1])])
        self.assertFalse(revisit_failures(pending, separate, counts, 3))
        self.assertEqual(len(pending), 1)
        repeat, = revisit_failures(pending, entry, counts, 7)
        self.assertEqual((repeat["failures"], repeat["origin"]), (2, 2))
        review, = revisit_failures(pending, dict(entry, claims=[dict(broken, hit=True)]), counts, 11)
        self.assertEqual((review["key"], review["state"]), (first["key"], "retested_hit"))
        self.assertFalse(pending)

    def test_contract_rejects_omissions_and_unknown_metrics(self):
        plan = json.loads((CONFIG/"v22_workplan.json").read_bytes())
        config = json.loads((CONFIG/"v22_health_metrics.json").read_bytes())
        self.assertEqual((len(catalog()["tasks"]), len(catalog()["categories"])), (78, 20))
        pending = deepcopy(plan)
        pending["tasks"]["79"] = dict(pending["tasks"]["01"])
        with self.assertRaises(ValueError):
            bind(pending, config)
        tagged = deepcopy(config)
        next(iter(tagged["review"].values())).append(79)
        with self.assertRaisesRegex(ValueError, "no outcome reader for capability 79"):
            bind(pending, tagged)
        unmeasured = deepcopy(config)
        unmeasured["readings"].pop("01")
        with self.assertRaisesRegex(ValueError, "no outcome reader for capability 01"):
            bind(plan, unmeasured)
        missing = deepcopy(config)
        next(iter(missing["review"].values())).pop()
        with self.assertRaises(ValueError):
            bind(plan, missing)
        config["readings"]["01"].append("untested_success")
        with self.assertRaises(ValueError):
            bind(plan, config)

    def test_kernel_execution_does_not_score_a_capability(self):
        scores = live_rates(Counter())
        self.assertIsNone(scores["goal_due"]["rate"])
        result = coverage(scores, {"incidence": 3}, expanded=True)
        self.assertEqual(result["tasks"]["09"]["state"], "kernel_only")
        self.assertFalse(result["tasks"]["09"]["measured"])
        self.assertEqual(result["tasks"]["40"]["state"], "waiting")
        self.assertEqual(result["tasks"]["41"]["state"], "waiting")
        self.assertIsNone(scores["position_feedback"]["rate"])
        self.assertIsNone(scores["vector_binding"]["rate"])
        self.assertEqual(sum(map(len, result["groups"].values())), 78)
        measured = coverage(live_rates(Counter(object_hits=0, object_compared=1)), {}, expanded=True)
        self.assertEqual(measured["tasks"]["09"]["measured"]["objects"]["rate"], 0)
        self.assertNotIn("passed", measured["tasks"]["09"])

    def test_session_resets_and_completed_mode_conservation(self):
        current = dict(session=184, sequence=3, operations={"incidence": 1, "authority": 2}, modes={"1": 1, "2": 1})
        first, delta = capture_native(None, current)
        self.assertEqual(sum(delta.values()), 3)
        self.assertNotIn("authority", delta)
        next_value = dict(current, sequence=4, operations={"incidence": 2, "authority": 2})
        second, delta = capture_native(first, next_value)
        self.assertEqual(delta, {"incidence": 1})
        with self.assertRaises(ValueError):
            capture_native(second, current)
        with self.assertRaises(ValueError):
            capture_native(first, dict(current, modes={}))
        self.assertEqual(sum(capture_native(second, dict(current, session=185))[1].values()), 3)
        log = dict(sessions=[dict(session=184, operations={"incidence": {"requests": 1}},
                                  authority_modes={"1": {"requests": 1}, "2": {"requests": 1}})], missing=[])
        self.assertEqual(verify_native({184: first}, log)["confirmed"], 1)
        with self.assertRaises(ValueError):
            verify_native({184: second}, log)
        self.assertEqual(verify_native({184: second}, dict(sessions=[], missing=[184]))["missing"], [184])

    def test_parameter_opportunities_are_not_executions(self):
        counters = {i: Counter() for i in range(1, 8)}
        counts = Counter()
        record = dict(command=[1, -1, -1], actions=[
            dict(id=1, legal=1, offered=1, ready=1, selected=1),
            dict(id=6, legal=4096, offered=2, ready=1, selected=0)])
        menu_reading(record, [1, 6], record["command"], counts, counters)
        self.assertEqual((counters[6]["ready_unused"], counters[6]["issued"]), (1, 0))
        self.assertEqual(live_rates(counts)["parameter_offering"]["trials"], 4097)
        self.assertRaises(ValueError, menu_reading, record, [1], record["command"], counts, counters)

    def test_reuse_requires_same_program_and_later_dispatch(self):
        memory = {}
        failed = dict(question="joint", definitions=["first", "second"], hit=False)
        counts, signals = Counter(), {}
        revisit_programs([failed, dict(failed)], memory, counts, signals, 2)
        self.assertFalse(counts["use_again"])
        revisit_programs([dict(failed, definitions=["other"], hit=True)], memory, counts, signals, 3)
        self.assertFalse(counts["use_again"])
        reuse = dict(failed, definitions=["second", "first"], hit=True)
        revisit_programs([reuse], memory, counts, signals, 4)
        self.assertEqual((reuse["previous_step"], counts["use_retry"], counts["use_retry_hits"]), (2, 1, 1))

    def test_precommitted_control_prefixes_on_recorded_frames(self):
        directory = Path(__file__).resolve().parents[2]/"docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence/common-control"
        raw = (directory/"committed.json").read_bytes()
        plans = json.loads(raw)["stages"]
        tested = {"first": "initial", "selected": "joint"}
        rows = {"first": [], "selected": []}
        with gzip.open(directory/"interventions.jsonl.gz") as stream:
            for item in map(json.loads, stream):
                if item["trial"] in rows and (item.get("side") == "tested" or item["kind"] in ("start", "finish")):
                    rows[item["trial"]].append(item)
        for trial, name in tested.items():
            plan = plans[name]
            stream = iter(rows[trial])
            self.assertEqual(next(stream)["sealed"], sha256(raw).hexdigest())
            expected = np.asarray(plan["reference"]).reshape(plan["extent"], order="F").copy()
            judgments = rows[trial][-1]["checks"][0]["scores"]
            counts = Counter()
            for index, (step, score) in enumerate(zip(plan["steps"], judgments, strict=True), 1):
                action, result = next(stream), next(stream)
                self.assertEqual(action["command"], step["command"])
                for x, y, old, new in step["writes"]:
                    self.assertEqual(expected[y, x], old)
                    expected[y, x] = new
                current = dict(step, sites=plan["sites"], members=plan["members"], question=plan["question"],
                               positions=plan["trace"][index-1], expected=expected.ravel(order="F").tolist(),
                               extent=plan["extent"], step=index, length=len(plan["path"]))
                commitment = dict(status="offered", adopted=True, issued=step["command"], current=current,
                                  id=plan["id"], step=index)
                signals = {}
                position = score["checked"]
                actual = assess_plan(commitment, action["command"], np.asarray(result["frames"][position]),
                                     counts, signals)
                witness = score["windows"][position]
                self.assertEqual(actual["missed"], witness["members"])
                for key in ("screen", "covered", "complete", "goal", "references", "outside", "projected"):
                    self.assertEqual(actual[key], witness[key])
                self.assertEqual("goal_due" in signals, index == len(judgments))
            self.assertEqual((counts["planned_end"], counts["goal_reached"]), (1, 1))
