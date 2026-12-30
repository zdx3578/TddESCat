"""Paid, unmeasured, outstanding and censored events must remain distinct in every window."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts import v22_window_chain as review
from scripts.v22_health import Monitor, identity


class Diagnostics(TestCase):
    def setUp(self):
        self.launch = dict(step_health_version=review.live.VERSION, step_health_contract=review.catalog()["digest"])
        self.follow = review.Followups("game", self.launch)
        self.source = Monitor("game", 5)
        self.source.boundary()
        self.link = self.follow.chain

    def receipt(self, observed=None, boundary="continuous"):
        i = self.source.steps+1
        command = [4, -1, -1]
        row = dict(step=i, segment=self.source.segment, action=command, before=f"e{i-1}", event=f"e{i}",
                   command=f"c{i}", source="control", boundary=boundary, decision=f"d{i}", prefix=f"p{i}",
                   failures=[], refused=[], progress=[0, 0])
        detail = {k: row[k] for k in ("before", "decision", "command", "source")}
        detail.update(menu=[4, 6], selected_action=command, level=0, next_level=0, claims=[], programs=[],
                      binding_reviews=[], requests_since_snapshot={"projection": 1})
        signal = {} if observed is None else {"signal": observed}
        step = self.source.record(row["event"], command, detail["menu"], boundary, Counter(native_requests=1),
                                  signal, detail)
        step.update(feedback=review.live.feedback(step), response=f"r{i}",
                    parent=self.link, version=self.launch["step_health_version"])
        self.link = identity(step)
        return row, step

    def test_unobserved_does_not_close_an_earlier_failure(self):
        for n, value in enumerate([False, None, False, None, None, True], 1):
            row, step = self.receipt(value)
            checked = self.follow.read(row, step)
            self.assertEqual(checked["open_signals"], 2 if n < 6 else 0)
        self.assertEqual([item["state"] for item in checked["feedback"]], ["recovered", "recovered"])
        self.assertEqual(step["feedback"][0]["origin"], 1)
        self.assertEqual(step["signals"]["signal"]["trials"], 3)
        self.assertEqual(self.follow.chain, self.link)
        self.assertIsNone(checked["modules"]["generated_reads"])

    def test_censor_and_real_new_failure_are_separate(self):
        self.follow.read(*self.receipt(False))
        second = self.follow.read(*self.receipt(boundary="terminal"))
        self.assertEqual(second["censored"]["signal"], 1)
        self.assertEqual(second["open_signals"], 0)
        self.source.boundary()
        third = self.follow.read(*self.receipt(False))
        self.assertEqual(([x["state"] for x in third["feedback"]], self.follow.pending["signal"]),
                         (["first", "first"], 3))
        self.assertEqual(self.follow.counts["censored_signals"], 2)

    def test_forged_order_menu_action_or_repair(self):
        row, step = self.receipt(False)
        for wrong in (dict(feedback=[]), dict(parent="elsewhere"), dict(pending=[]), dict(action=[4, 1, 2]),
                      dict(signals={"signal": step["signals"]["signal"]}),
                      dict(details=dict(step["details"], decision="elsewhere")),
                      dict(details=dict(step["details"], menu=[6])),
                      dict(details=dict(step["details"], requests_since_snapshot={})),
                      dict(details=dict(step["details"], binding_reviews=[{"state": "retested_hit"}]))):
            self.assertRaises(ValueError, review.Followups("game", self.launch).read, row, dict(step, **wrong))
        route = dict(before=row["before"], event=row["event"], menu=[4, 6], selected=row["action"],
                     without=row["action"], changed=True, boundary="continuous")
        self.assertRaises(ValueError, self.follow.read, dict(row, generated_route=route), step)

    def test_changed_failure_origin_even_if_feedback_was_recomputed(self):
        self.follow.read(*self.receipt(False))
        row, step = self.receipt(False)
        step["signals"]["signal"]["followup_of"] = 2
        step["feedback"] = review.live.feedback(step)
        self.assertRaises(ValueError, self.follow.read, row, step)


class ClosedWindows(TestCase):
    def setUp(self):
        self.windows = [dict(first=1, last=5, tail=False), dict(first=6, last=6, tail=True)]
        rows = [dict(step=i, event=f"e{i}", action=[4, -1, -1], receipt=i*10,
                     diagnosed=i*10+1, reviewed=110, adjudicated=i*10+2 if i < 6 else None) for i in range(1, 7)]
        first = dict(step=6, event="e6", status="received", window=True)
        problems = [dict(id="first", owner="construction", start=4, origin="e4", state="disposed",
                         attempts=[dict(id="a", submitted_at=4, first_disposition=first)]),
                    dict(id="second", owner="service", start=6, origin="e6", state="pending", attempts=["e6"])]
        self.audit = dict(ordinary=6, feedback_effects={"problems": problems},
                          windows=[dict(start=1, end=5, tail=False, terminal_residuals=dict(due=15, verified=15)),
                                   dict(start=6, end=6, tail=True, terminal_residuals=dict(due=3, verified=1,
                                                                                          violated=1, inconclusive=1))],
                          computation_windows=[dict(window="window/1/5"), dict(window="window/6/6")])
        issues = review.timing.linked_dispositions(self.audit["feedback_effects"], rows)
        self.data = dict(rows=rows, requests=[dict(issues[0], at=67), dict(issues[1], at=None)])

    def test_first_disposition_crosses_window_without_reassigning_the_cost(self):
        samples, responses = review.latency_windows(self.data, self.windows, self.audit)
        self.assertEqual((len(samples), len(responses)), (6, 2))
        self.assertEqual(self.windows[0]["latency"]["disposition"]["lag"]["maximum"], 2)
        self.assertEqual(self.windows[0]["latency"]["reviewed"]["lag"]["maximum"], 5)
        self.assertEqual(self.windows[1]["latency"]["disposition"]["unknown"], 1)
        self.assertEqual(self.windows[1]["latency"]["adjudicated"]["unknown"], 1)
        self.assertEqual(self.windows[1]["problem_states"]["pending"], 1)
        self.assertEqual(self.windows[1]["residuals"]["violated"], 1)

    def test_missing_or_moved_checks_and_false_success(self):
        for change in ({"tail": False}, {"first": 5}, {"last": 5}):
            windows = [self.windows[0], dict(self.windows[-1], **change)]
            self.assertRaises(ValueError, review.latency_windows, self.data, windows, self.audit)
        for change in ({"windows": self.audit["windows"][:1]},
                       {"computation_windows": self.audit["computation_windows"][:1]}):
            self.assertRaises(ValueError, review.latency_windows, self.data, self.windows, dict(self.audit, **change))
        for change in (dict(origin="e1"), dict(at=None), dict(attempt="foreign")):
            data = deepcopy(self.data)
            data["requests"][0].update(change)
            self.assertRaises(ValueError, review.latency_windows, data, self.windows, self.audit)
        self.audit["windows"][1]["terminal_residuals"]["violated"] = 0
        self.assertRaises(ValueError, review.latency_windows, self.data, self.windows, self.audit)

    def test_declared_missing_work_retains_residuals_without_claiming_a_computation(self):
        self.audit["computation_windows"].pop()
        review.latency_windows(self.data, self.windows, self.audit, missing=["window/6/6"])
        self.assertIsNone(self.windows[-1]["computation"])
        self.assertEqual(self.windows[-1]["residuals"]["inconclusive"], 1)
        self.assertRaises(ValueError, review.latency_windows, self.data, self.windows, self.audit,
                          missing=["window/1/5"])
        self.audit["computation_windows"].append(self.audit["computation_windows"][0])
        self.assertRaises(ValueError, review.latency_windows, self.data, self.windows, self.audit,
                          missing=["window/6/6"])

    def test_disjoint_measured_phases_and_nonzero_unmeasured_tail(self):
        rows = [dict(step=i, command=f"c{i}", failures=[], progress=[0, 0], boundary="continuous")
                for i in range(1, 7)]
        trace = dict(ledger=[], per_command={}, total_ns=dict(public_roundtrip=12, persist_check=18),
                     unmeasured_tail=[[1, "c6", "learning"]], missing_or_repeated=[])
        for row in rows:
            entry = dict(public_roundtrip=2, persist_check=3)
            trace["per_command"][row["command"]] = entry
            for phase, ns in entry.items():
                trace["ledger"].append(dict(command=row["command"], generation=1, sequence=len(trace["ledger"]),
                                            stage=phase, elapsed_ns=ns))

        def totals(part):
            life = review.lifecycle
            return dict(generated_methods={}, generated_reads={}, generated_route=life.route_summary(part),
                        generated_by_action=life.by_action(part), capability=life.finite_window(part))

        def group(a, n):
            return dict(first=a, last=a+n-1, tail=n < 5, progress=[0, 0], checked=n, statuses={"continuous": n},
                        phases_ns=dict(public_roundtrip=2*n, persist_check=3*n), forecasts={}, projection={},
                        reranked=0, work={}, losses=0, biggest_stage="persist_check", **totals(rows[a-1:a-1+n]))

        summary = dict(actions=6, windows=[group(1, 5), group(6, 1)], **totals(rows))
        windows, clocks = review.physical_windows(rows, summary, trace)
        self.assertEqual([p["measured_ns"] for p in windows], [25, 5])
        self.assertEqual((clocks["measured_ns"], len(clocks["open_intervals"])), (30, 1))
        for field, wrong in (("work", {"cost": 1}), ("losses", 1), ("biggest_stage", "public_roundtrip"),
                             ("phases_ns", {"persist_check": 5}), ("statuses", {}), ("forecast", None)):
            forged = deepcopy(summary)
            forged["windows"][1]["forecasts" if field == "forecast" else field] = wrong
            self.assertRaises(ValueError, review.physical_windows, rows, forged, trace)


class BlindInventory(TestCase):
    def test_unknown_preserved_in_all_denominators(self):
        grades = sorted(review.GRADES)
        table = dict(grades=dict.fromkeys(grades), views=[dict(index=i) for i in range(11)], counts={},
                     unresolved=dict(reasons={}, counts={}))
        for field, n in review.BLIND.items():
            table[field] = [dict(index=i, source=i, target="b", layer=i, status="unverified", reason="missing")
                            for i in range(n)]
            table["counts"][field] = dict.fromkeys(grades, 0)
            table["unresolved"]["reasons"][field] = {"missing": n}
            table["unresolved"]["counts"][field] = n
        self.assertEqual(review.check_blind(table)["feedback"]["unverified"], 140)
        table["feedback"][0]["status"] = "no_opportunity"
        self.assertRaises(ValueError, review.check_blind, table)
        groups = {"waiting": sorted(review.TASKS)}
        self.assertEqual(review.task_readings(groups), groups)
        self.assertRaises(ValueError, review.task_readings, dict(groups, reading=["78"]))
        self.assertRaises(ValueError, review.task_readings, {"waiting": groups["waiting"][:-1]})


class PhysicalReads(TestCase):
    def setUp(self):
        self.windows = [dict(first=1, last=5), dict(first=6, last=6)]
        self.events = [dict(step=0, event="r", action=[0])]
        self.events += [dict(step=i, event=f"e{i}", action=[1]) for i in range(1, 7)]
        self.events += [dict(step=6, event="r2", action=[0])]
        timeline = [dict(attempt=1, obligation="dispatch/r", first_read=.3, reader="reset_boundary"),
                    dict(attempt=3, obligation="dispatch/e1", first_read=.2, reader="window"),
                    dict(attempt=4, obligation="owners/e6", first_read=.6, reader="owner_followup"),
                    dict(attempt=5, obligation="settlement/e6"),
                    dict(attempt=7, obligation="dispatch/r2"),
                    dict(attempt=8, obligation="window/1/5")]
        self.evidence = dict(timeline=timeline, dispositions={"effective": 6}, first_reads=3, unread=[5, 7, 8],
                             currently_unread=[5, 7], readers=dict(reset_boundary=1, window=1, owner_followup=1),
                             followups=[dict(window="window/1/5", status="window_superseded")],
                             unread_reset_dispatches=[7], worker_cpu_seconds={"window": 1},
                             worker_occupied_seconds={"window": 1.2})
        self.replay = dict(published=False, supported=True, reads=[
            dict(reader="reset_boundary", inputs=[1, 3], evidence=dict(reset="r", successor="e1")),
            dict(reader="owner_followup", inputs=[4], evidence=dict(event="e6"))])

    def test_physical_call_can_consume_an_already_credited_input(self):
        data = review.delivery_windows(self.windows, self.evidence, self.replay, self.events)
        self.assertEqual(data["physical_calls"], dict(owner_followup=1, reset_boundary=1))
        self.assertEqual(sum(data["first_inputs"].values()), 3)
        self.assertEqual(data["active_unread"], [5, 7])
        self.assertFalse(data["consumers"]["published"])
        self.assertEqual([r["attempt"] for r in data["resets"]], [1, 7])
        self.assertEqual(self.windows[0]["readers"], {"window": 1})
        self.assertFalse(self.windows[0]["unread"][0]["active"])
        self.assertTrue(self.windows[1]["unread"][0]["active"])
        self.assertEqual(self.windows[1]["readers"], {"owner_followup": 1})
        self.assertFalse(data["charged_to_solver"])

    def test_wrong_inputs_duplicate_and_replaced_obligation(self):
        for change in (dict(supported=False), dict(reads=None), dict(reads=None, supported=False, published=True)):
            self.assertRaises(ValueError, review.delivery_windows, self.windows, self.evidence,
                              dict(self.replay, **change), self.events)
        for change in ({"first_reads": 4}, {"currently_unread": [1]}, {"currently_unread": [5, 5]},
                       {"unread_reset_dispatches": []}, {"readers": dict(owner_followup=3)},
                       {"followups": [dict(window="window/6/8")]}):
            self.assertRaises(ValueError, review.delivery_windows, self.windows,
                              dict(self.evidence, **change), self.replay, self.events)
        a, b = self.replay["reads"]
        for wrong in ([b], [a], [a, b, b], [a, dict(b, inputs=[1])], [dict(a, inputs=[3, 1]), b]):
            self.assertRaises(ValueError, review.delivery_windows, self.windows, self.evidence,
                              dict(self.replay, reads=wrong), self.events)
        self.assertRaises(ValueError, review.delivery_windows, self.windows, self.evidence, self.replay,
                          [self.events[0], self.events[2], self.events[1], *self.events[3:]])
        self.evidence["timeline"][-1]["obligation"] = "owners/elsewhere"
        self.assertRaises(ValueError, review.delivery_windows, self.windows, self.evidence, self.replay, self.events)


class PredictionEffects(TestCase):
    def setUp(self):
        self.rows = [dict(capability=dict(uses=[], status=state, changed=True, selected=2, errors=[5, 6, 6],
                                          needed=[1, 20], missing=[miss, miss], outcomes=[2, 3, 3],
                                          comparisons=3, revision=dict(positions=20, status="partial")))
                     for state, miss in (("settled", 0), ("partial", 2))]
        methods = dict(proposed=9, unknown=2, used=7, supported=4, refuted=3, role_terminal=7,
                       improved=3, regressed=2, both_right=1, both_wrong=1)
        self.summary = dict(capability=review.lifecycle.finite_window(self.rows), generated_methods=methods)

    def test_real_loss_delta_and_partial_joint_use_are_separate(self):
        observations = review.prediction_contrasts(self.rows, self.summary)
        x = observations["finite_vs_plain"]
        self.assertEqual((x["observations"], x["delta"], x["partial_delta"]), (40, -2, -1))
        self.assertEqual((x["complete_improved"], x["complete_regressed"]), (2, 3))
        self.assertEqual(observations["finite_vs_last"]["delta"], 0)
        self.assertEqual(observations["method_vs_same_precolour"]["delta"], 1)
        for change in (dict(role_terminal=8), dict(both_right=0)):
            altered = dict(self.summary, generated_methods=dict(self.summary["generated_methods"], **change))
            self.assertRaises(ValueError, review.prediction_contrasts, self.rows, altered)
        self.summary["capability"]["better_than_plain"] = 0
        self.assertRaises(ValueError, review.prediction_contrasts, self.rows, self.summary)

    def test_without_largest_gain_and_no_opportunity(self):
        def x(n, delta):
            return dict(panel=dict(status="measured", observations=n, delta=delta, unit="paid_position"))
        empty = review.prediction_contrasts([], dict(capability={}, generated_methods={}))
        self.assertEqual(empty["method_vs_same_precolour"]["status"], "no_opportunity")
        rows = dict(one=x(12, -4), two=x(6, 4), three=x(3, 0), four=dict(panel=empty["finite_vs_plain"]))
        result = review.cohort(rows)["panel"]
        self.assertEqual(result["total"], dict(games=3, observations=21, delta=0))
        self.assertEqual(result["without_largest_gain"], dict(games=2, observations=15, delta=-4))
        self.assertEqual(result["without_most_observations"]["delta"], 4)
        self.assertEqual(result["outcomes"], dict(improved=1, regressed=1, tie=1, no_comparable_prediction=1))
        rows.pop("two")
        self.assertIsNone(review.cohort(rows)["panel"]["largest_gain"])
        rows["four"]["panel"]["delta"] = 0
        self.assertRaises(ValueError, review.cohort, rows)

    def test_historical_methods_keep_non_terminal_readers_out_of_prediction_ties(self):
        measurements = review.lifecycle.method_totals(dict(
            first=[self.summary["generated_methods"]], other=[dict(used=9, proposed=9, supported=9)],
            unseen=[{}], waiting=[dict(proposed=2, unknown=2)]))
        result = review.archived_methods(measurements)
        self.assertEqual(result["outcomes"], dict(improved=1, other_roles_only=1, no_opportunity=1, unsettled=1))
        self.assertEqual(result["largest_gain"], "first")
        self.assertIsNone(result["without_largest_gain"]["delta"])
        self.assertIsNone(result["net_savings_ns"])
        measurements["largest_gain"] = "other"
        self.assertRaises(ValueError, review.archived_methods, measurements)


class SealedCases(TestCase):
    def test_independent_launch_checks_worker_count_disk_and_original_resource_sample(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        checks = root/"checks"
        checks.mkdir()
        manifest = checks/"manifest.json"
        status = dict(workers=3, stage="public50",
                      start=dict(available=35 << 30, cores=12, free_disk=15 << 30, load=[1, 1.25, 0]))
        policy = dict(jobs=25, per_game_gib=7, reserve_gib=12, minimum_disk_gib=10)
        launch = dict(commit="a"*40, step_health_version=1)
        opening = dict(launch, workers=3)
        expected = review.write(checks, "manifest.json", opening)
        self.assertEqual(review.verification_launch(root, status, launch, policy), expected)
        for changes in (dict(available=32 << 30), dict(cores=11), dict(free_disk=9 << 30),
                        dict(free_disk=True), dict(load=[True]*3), dict(load=[])):
            altered = dict(status, start=dict(status["start"], **changes))
            self.assertRaises(ValueError, review.verification_launch, root, altered, launch, policy)
        for changes in (dict(workers=4), dict(workers=True), dict(step_health_version=True), dict(extra=0)):
            manifest.write_text(json.dumps(dict(opening, **changes)))
            self.assertRaises(ValueError, review.verification_launch, root, status, launch, policy)
        manifest.write_text('{"workers":3,"workers":3}')
        self.assertRaises(ValueError, review.verification_launch, root, status, launch, policy)

    def test_reject_partial_or_unsealed_and_no_overwrite(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        case = root/"checks"/"one"
        case.mkdir(parents=True)
        for status in ("running", "failed", "audited"):
            (case/"status.json").write_text(json.dumps(dict(game="one", status=status)))
            self.assertRaises(ValueError, review.case_receipts, root, "one", {})
        self.assertRaises(ValueError, review.one_case, root, "0"*40, "one", case/"copy.json")
        self.assertRaises(ValueError, review.case_launch, root, "HEAD", "one")
        review.write(root, "new.json", dict(x=1))
        self.assertRaises(FileExistsError, review.write, root, "new.json", dict(x=2))
        self.assertEqual(review.read(root, "new.json")[1], dict(x=1))

    def test_wrong_stage_even_if_game_is_in_catalog(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        build = review.capabilities.git("rev-parse", "HEAD").decode().strip()
        game = review.chain.settings(build)["games"][0]
        review.write(root, "status.json", dict(stage="transfer", schema=22, started_ns=5))
        self.assertRaises(ValueError, review.case_launch, root, build, game)
