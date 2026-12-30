"""The 06 inventory is a contract, not a count of completed migrations."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts import v22_capabilities as C


class CapabilityEvidence(unittest.TestCase):
    def setUp(self):
        self.older = C.git('rev-parse', 'HEAD~1').decode().strip()
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()

    def save(self, name, value):
        raw = json.dumps(value).encode()
        (self.root/name).write_bytes(raw)
        return sha256(raw).hexdigest()

    def suite(self, build):
        manifest = dict(stage="regression", verifier=dict(commit=build, dirty=False),
                        source_tree=C.git("rev-parse", build+"^{tree}").decode().strip())
        files = C.checker_inventory(build)
        if files:
            blobs = C.snapshot(build, files)
            manifest["verifier"]["scope_version"] = 2
            for key, folder in C.CHECKER_DIRS.items():
                manifest["verifier"][key] = {Path(f).name: sha256(v).hexdigest()
                    for f, v in blobs.items() if str(Path(f).parent) == folder}
        name = "julia-v22_commitment"
        raw = b"title | 21 21 1.2s\n"
        (self.root/(name+".log")).write_bytes(raw)
        self.save(name+".command.json", dict(start_ns=2, end_ns=3, code=0, log=name+".log",
                  log_sha256=sha256(raw).hexdigest(), command=["julia", "tests/julia/v22_commitment.jl"],
                  passed=21, sections=1))
        return dict(schema=22, stage="regression", started_ns=1, ended_ns=4, complete=True,
                    summary=dict(julia={name: 21}), manifest=self.save("manifest.json", manifest))

    def check(self, *roots, build="HEAD"):
        return C.verify(build, list(roots), None, self.root)

    def test_full_monitor_build_pins_every_verifier_and_policy_input(self):
        from unittest.mock import patch
        from scripts.v21_capture_identity import verifier_identity

        current = verifier_identity()
        self.assertIn("v22_health_metrics.json", current["configuration"])
        self.assertIn("window_observer.py", current["observers"])
        self.assertIn("test_v21_read_generation.py", current["benchmarks"])
        self.assertTrue({"v22_read_health.py", "v22_relation_review.py", "v22_role_health.py"}
                        <= current["scripts"].keys())
        # Also test a dirty development tree, where HEAD predates the new manifest.
        paths = {d+"/"+n for group, d in C.CHECKER_DIRS.items() for n in current[group]}
        with patch.object(C, "checker_inventory", return_value=paths):
            self.assertEqual(set(C.verifier_files(current)), paths)
            for group in C.CHECKER_DIRS:
                missing = {**current, group: dict(current[group])}
                name, _ = missing[group].popitem()
                self.assertRaises(ValueError, C.verifier_files, missing)
                missing[group][name] = None
                self.assertRaises(ValueError, C.verifier_files, missing)
            self.assertRaises(ValueError, C.verifier_files, dict(current, scope_version=1))

    def test_immutable_contract(self):
        original = C.git("show", C.PLAN+":"+C.INDEX)
        with self.assertRaises(ValueError):
            C.read_index(original.replace(b"01 Public", b"09 Public"))
        report = self.check()
        self.assertEqual(len(report["items"]), 78)
        self.assertEqual(report["summary"]["owners"], C.OWNERS)
        self.assertEqual([r["id"] for r in report["items"]], [f"{i:02d}" for i in range(1, 79)])
        self.assertTrue(all(len(r["unknown"]) == len(C.FACETS) and r["test"] for r in report["items"]))
        self.assertIn("未知", C.render(report))
        self.assertFalse(any(report["summary"]["observed"].values()))

    def test_runtime_plan_binds_origins_without_conferring_credit(self):
        items = C.read_index(C.git("show", C.PLAN+":"+C.INDEX))
        raw = (C.ROOT/"config/v22_workplan.json").read_bytes()
        with self.assertRaises(ValueError):
            C.bind_workplan(items, raw+b" ")
        with self.assertRaises(ValueError):
            C.bind_workplan([*items[:-1], items[5]], raw)
        plan = C.bind_workplan(items, raw)
        self.assertEqual([sum(r["work"]["milestone"] == n for r in items) for n in (1, 2)], [44, 34])
        self.assertEqual([r["id"] for r in items if r["work"]["route_at_review"] == "未连主路"], ["40", "41"])
        self.assertEqual([r["id"] for r in items if "05" in r["work"]["categories"]],
                         ["18", "26", "28", "29", "39", "54"])
        self.assertTrue(all("observed" not in r and r["work"]["acceptance"] for r in items))
        self.assertEqual(len(plan["categories"]), 20)
        self.assertEqual(plan["source"], C.REVIEW)

    def test_read_method_summary_cannot_detach_from_both_julia_inputs(self):
        names = ["read_legacy.json", "read_screening.json"]
        cases = dict(command=["checker", *names], paired={n: self.save(n, [n]) for n in names})
        for sealed in (None, {}, {names[0]: cases["paired"][names[0]]}):
            with self.assertRaisesRegex(ValueError, "Missing read generation"):
                C.checked_read_generation(self.root, dict(cases, paired=sealed), {})
        with self.assertRaisesRegex(ValueError, "Missing read generation"):
            C.checked_read_generation(self.root, dict(cases, command=names[::-1]), {})
        self.save(names[-1], [names[0]])
        with self.assertRaisesRegex(ValueError, "changed evidence file"):
            C.checked_read_generation(self.root, cases, {})

    def test_horizon_never_transfers_charges_between_games_or_attempts(self):
        from scripts.v22_receipts import batch_horizon

        games = [str(i) for i in range(25)]
        for budget in (50, 300):
            entries = {k: dict(selected=budget, earlier=0, win=False) for k in games}
            result = batch_horizon(games, budget, entries)
            self.assertTrue(result["full_horizon"] and result["full_charges"])
            self.assertEqual(result["charged"], 25*budget)
            entries["0"].update(selected=budget-1, earlier=1)
            retry = batch_horizon(games, budget, entries)
            self.assertTrue(retry["full_charges"])
            self.assertFalse(retry["full_horizon"])
            self.assertEqual(retry["selected"], 25*budget-1)
            entries["0"].update(earlier=0, win=True)
            early = batch_horizon(games, budget, entries)
            self.assertEqual(early["early_wins"], ["0"])
            self.assertFalse(early["full_charges"])
            self.assertEqual(early["incomplete"], [])
            entries["0"]["win"] = False
            self.assertEqual(batch_horizon(games, budget, entries)["incomplete"], ["0"])
            for value in (budget+1, -1, True):
                entries["1"]["selected"] = value
                with self.assertRaises(ValueError):
                    batch_horizon(games, budget, entries)
            with self.assertRaises(ValueError):
                batch_horizon(games[:-1], budget, entries)

    def test_computation_requires_the_named_cases_once_and_the_bound_command(self):
        status = self.suite(self.older)
        status["summary"]["compute"] = 3
        self.save("status.json", status)
        with self.assertRaises(ValueError):
            self.check(self.root)
        command = ["python", "-I", "-B", "-c",
                   'import sys,unittest;sys.path.insert(0,"python/compute/src");unittest.main(module=None)',
                   "discover", "-s", "python/compute/tests", "-p", "test_*.py", "-v"]
        ids = ["test_learning.ComputeLearningTest.test_circuit_mask_and_resume",
               "test_design_batch.ProspectiveBatch.test_every_draw_and_projection_with_rebinding",
               "test_posterior.JointReceiptPosterior.test_parameter_update_reuses_the_same_weighted_log_likelihood"]

        def write(tests, argv):
            text = "".join(f"{test.split('.')[-1]} ({test}) ... ok\n" for test in tests)
            raw = (text+"\n---\nRan 3 tests in 2.00s\n\nOK\n").encode()
            (self.root/"compute.log").write_bytes(raw)
            self.save("compute.command.json", dict(start_ns=2, end_ns=3, code=0, log="compute.log",
                      log_sha256=sha256(raw).hexdigest(), command=argv))
        for cases, argv in [(ids, command[:-1]), (ids[:2]+ids[:1], command), (ids[:2]+["x.y.test_z"], command)]:
            write(cases, argv)
            with self.assertRaises(ValueError):
                self.check(self.root)
        write(ids, command)
        row = self.check(self.root, build=self.older)["items"][51]
        self.assertEqual(row["observed"]["specialist"], 1)
        self.assertIn("dispatch", row["unknown"])

    def test_paired_native_runs_require_the_right_readers_and_original_files(self):
        for name, (selectors, files, required) in C.PAIRED_RECEIPTS.items():
            argv = ["python", "-B", "-m", "unittest", "-v", *("tests.python."+entry for entry in selectors)]
            item = dict(command=argv, paired={path: self.save(path, [name]) for path in files})
            ids = sorted(required)
            def output(names):
                rows = "".join(f"{test.split('.')[-1]} (tests.python.{test}) ... ok\n" for test in names)
                unit = "test" if len(names) == 1 else "tests"
                return (rows+f"\n---\nRan {len(names)} {unit} in 0.99s\n\nOK\n").encode()
            raw = output(ids)
            self.assertEqual(C.paired_receipts(self.root, name, item, raw)["checked"], ids)
            for bad in (output(ids[:-1]), output(ids+ids[:1]), raw.replace(b"ok", b"skipped", 1)):
                self.assertRaises(ValueError, C.paired_receipts, self.root, name, item, bad)
            self.assertRaises(ValueError, C.paired_receipts, self.root, name, dict(item, command=argv[:-1]), raw)
            self.save(next(iter(files)), ["foreign"])
            self.assertRaises(ValueError, C.paired_receipts, self.root, name, item, raw)

    def test_verbose_status_is_bound_to_its_own_source_docstring(self):
        from unittest.mock import patch
        test = "test_bound.Reader.test_request"
        source = b'class Reader:\n    def test_request(self):\n        """The original purpose.\nExtra details."""\n'
        label = "test_request ("+test+")"
        def successes(text):
            with patch.object(C, "snapshot", return_value={"tests/python/test_bound.py": source}):
                return C.python_successes(text.encode(), self.older, {test})[test]
        valid = label+"\nThe original purpose. ... ok"
        self.assertEqual(successes(valid), 1)
        self.assertEqual(successes(label+" ... ok\n"+valid), 2)
        self.assertEqual(successes(valid.replace("original", "forged")), 0)
        self.assertEqual(successes(valid.replace("ok", "skipped 'reason'")+"\nok"), 0)
        self.assertEqual(successes(label+"\nok"), 0)
        self.assertEqual(successes(label+"\nwrong ... ok\nok"), 0)
        self.assertEqual(successes(label+" ... logs\ntest_bad (other.B.test_bad) ... ok"), 0)

    def test_only_present_required_python_groups_are_evidence(self):
        from unittest.mock import patch
        group = "test_v21_review_delivery."
        test = group + "Delivery.test_order"
        status = self.suite(self.older)
        progress = dict(discovered=1, skipped=0, required={group: [test]})
        status["summary"]["python"] = progress
        intro = "required=('test_v21_review_delivery.',)"
        source = f'IMPORTS=""\nPYTHON={intro!r}\n'.encode()
        self.save("tests.json", dict(tests=[test], skipped={}, required=progress["required"]))
        observed = []
        def examine(body, script=intro):
            raw = (body + "\nRan 1 tests in 1.3s\nOK\n").encode()
            (self.root/"unittest.log").write_bytes(raw)
            self.save("unittest.command.json", dict(command=["python", "-B", "-c", script, "tests.json"],
                      log="unittest.log", code=0, start_ns=2, end_ns=3, log_sha256=sha256(raw).hexdigest()))
            with patch.object(C, "snapshot", return_value={"scripts/v22_regression.py": source}):
                C.python_probes(self.root, status, lambda ts, fs, **s: observed.append((ts, fs)))
        row = "test_order (" + test + ") ... details\nok"
        examine(row)
        self.assertEqual(observed, [((77,), ["specialist"])])
        self.assertRaises(ValueError, examine, row+"\n"+row)
        self.assertRaises(ValueError, examine, row, "pass")
        self.assertRaises(ValueError, examine, row.replace("ok", "skipped 'missing'"))
        progress["required"] = {}
        self.assertRaises(ValueError, examine, row)

    def test_cross_level_is_not_cross_game_credit(self):
        sealed = dict(trials=200, compared=100, exact=80, failed=20)

        def observed(**counts):
            calls = []
            C.transfer_sources({**sealed, **counts}, {},
                               lambda tasks, fields, **info: calls.append((tasks, fields, info)))
            return [(f, d) for tasks, f, d in calls if 34 in tasks]
        self.assertEqual(observed(), [])
        self.assertEqual(observed(game_queries=0, game_used=0), [])
        self.assertEqual(observed(game_queries=4, game_used=0), [(["production"], dict(queries=4))])
        self.assertEqual(observed(game_queries=4, game_used=1)[1], (["dispatch"], dict(compared=1)))
        for change in (dict(game_queries=5), dict(game_used=1), dict(game_queries=0, game_used=1),
                       dict(game_queries=101, game_used=101), dict(game_queries=201, game_used=0)):
            with self.assertRaises(ValueError):
                observed(**change)

    def test_never_promote_older_build(self):
        self.save("status.json", self.suite(self.older))
        report = self.check(self.root)
        self.assertTrue(report["items"][1]["previous"])
        self.assertFalse(any(report["summary"]["observed"].values()))
        current = self.check(self.root, build=self.older)
        self.assertEqual(current["items"][1]["observed"]["specialist"], 1)
        self.assertIn("dispatch", current["items"][1]["unknown"])
        self.assertFalse(current["items"][1]["previous"])
        with self.assertRaises(ValueError):
            self.check(self.root, self.root)

    def test_rejects_unfinished_or_changed(self):
        status = self.suite(self.older)
        for change in (dict(complete=False), dict(manifest="other"), dict(ended_ns=0),
                       dict(summary=dict(julia={"julia-v22_commitment": 42}))):
            self.save("status.json", {**status, **change})
            with self.assertRaises(ValueError):
                self.check(self.root)
        self.save("status.json", status)
        (self.root/"julia-v22_commitment.log").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.check(self.root)

    def test_output_without_actual_read_is_not_consumption(self):
        rows = [dict(id="01", observed=dict.fromkeys(C.FACETS, 0), evidence=[])]
        report = dict(stages=[dict(build=C.START)], evidence=[], build=C.START, items=rows)
        for facet in ("independent", "specialist", "replay", "intervention", "specialist_withdrawal"):
            C.add_evidence(report, 0, [1], [facet], key="source")
            self.assertEqual(rows[0]["observed"][facet], 1)
        for facet in ("production", "dispatch", "withdrawal"):
            self.assertEqual(rows[0]["observed"][facet], 0)

    def test_interventions_bind_the_full_predecessor(self):
        import gzip

        planned = [6, 3, 4]
        before = dict(action=[0, -1, -1], response={"id": 0, "color": 1})
        target = {"id": 6, "color": 3}
        schedule = dict(prefix=C.digest([before]), commands=[planned])
        summary = dict(schedule=self.save("schedule.json", schedule), confirmed=1, verified_prefix=1)
        name = "trial-001.jsonl.gz"
        arm = dict(arm=name, status="aligned", verified=1, receipt=C.digest(target))
        lines = []
        for i, (act, value) in enumerate(((before["action"], before["response"]), (planned, target))):
            ticket = dict(step=i, source="PublicSDK", arm=name, seal=summary["schedule"], game="sample", command=act)
            lines.extend((dict(ticket=ticket, sent_ns=1), dict(reply=value, digest=C.digest(value), received_ns=2)))

        def replay():
            raw = gzip.compress(b"\n".join(json.dumps(x).encode() for x in lines))
            (self.root/name).write_bytes(raw)
            arm["sha256"] = sha256(raw).hexdigest()
            self.save("outcomes.json", dict(trials=[arm], answers=[[3]]))
            C.interventions(self.root, "readers", summary, lambda *args, **kwargs: None)

        replay()
        lines[1]["reply"]["color"] = 0
        lines[1]["digest"] = C.digest(lines[1]["reply"])
        with self.assertRaises(ValueError):
            replay()

    def test_release_requires_full_ordered_same_build_evidence(self):
        from copy import deepcopy

        build = self.older
        stages = {}
        kinds = ("regression", "replay", "public50", "intervention", "public300", "transfer",
                 "methods", "readers", "derived", "refine", "constructions")
        for n, kind in enumerate(kinds):
            stages[kind] = dict(stage=kind, build=build, scope="p", start=2*n+1, end=2*n+2,
                                issues=[], manifest=f"m{n}", status=f"s{n}")
        for kind, source in (("intervention", "public50"), ("transfer", "public300")):
            stages[kind]["parent"] = {k: stages[source][k] for k in ("manifest", "status")}

        for key in ("derived", "constructions", "refine"):
            stages[key]["derivation"] = dict(source="s8", commit=build, seal="schedule", arms="outcomes")

        for key in ("public50", "intervention"):
            stages[key]["handoffs"] = {str(i): dict(commitment=f"same-event-{i}") for i in range(25)}

        def assessment(items):
            return {k: check["eligible"] for k, check in C.release(build, items).items()}

        self.assertEqual(assessment(list(stages.values())[::-1]), dict(m1=True, m2=True))
        self.assertEqual(assessment([stages["public300"]]), dict(m1=False, m2=False))
        self.assertEqual(assessment(list(stages.values())[:4]), dict(m1=True, m2=False))
        self.assertEqual(assessment([*stages.values(), stages["public50"]]), dict(m1=False, m2=False))
        disconnected = deepcopy(stages["intervention"]["handoffs"])
        disconnected["2"]["commitment"] = disconnected["7"]["commitment"]
        for key, edit in [
            ("intervention", dict(handoffs=disconnected)), ("public50", dict(handoffs={})),
            ("public50", dict(build="older")), ("intervention", dict(scope=None)),
            ("intervention", dict(start=6)), ("replay", dict(scope="q")),
            ("regression", dict(issues=["missing_regressions"])), ("public50", dict(issues=["short_horizon"])),
            ("intervention", dict(parent=dict(manifest="m2", status="other"))),
            ("transfer", dict(parent=dict(manifest="another", status="s4"))),
            ("public300", dict(issues=["incomplete_review"])), ("methods", dict(build="earlier")),
            ("refine", dict(derivation={"source": "other"})), ("constructions", dict(start=1)),
        ]:
            rows = deepcopy(stages)
            rows[key].update(edit)
            with self.subTest(step=key, change=edit):
                self.assertEqual(assessment(rows.values()), dict(m1=key not in kinds[:4], m2=False))

    def test_opportunities_dispatch_uses_and_missing_parameters_are_distinct(self):
        counts = {1: dict(counts=dict(menus=2, legal=2, issued=1, continuous=1, object_paid=2)),
                  7: dict(counts=dict(menus=1, issued=1, unreported_offers=1)),
                  6: dict(counts=dict(menus=1, legal=4096, ready=3))}
        uses = [dict(action=[1, -1, -1], next_consumption=x) for x in [None, dict(served=0)]]
        observed = dict(event="step", law="joint", origin=[2, 3], action=[1, -1, -1],
                        status="later", strata=["new_level"], hit=False)
        rows = C.action_coverage([counts], uses, [dict(chains=[observed, observed], unique=1)])
        self.assertEqual(rows[1]["counts"]["later_missed"], 1)
        self.assertEqual(rows[1]["counts"]["new_level"], 1)
        self.assertEqual(set(rows), set(range(1, 8)))
        self.assertEqual(rows[1]["counts"]["consumed_not_issued"], 1)
        self.assertEqual(rows[1]["counts"]["no_later_use"], 1)
        self.assertIsNone(rows[1]["rates"]["object_success"])
        self.assertEqual(rows[2]["opportunity"], "none")
        self.assertEqual(rows[6]["outcome"], "unissued")
        self.assertEqual(rows[7]["opportunity"], "unreported")
        self.assertEqual(rows[7]["outcome"], "incomparable")
        report = dict(stage="public50", by_action=rows, selected=2, charged=2, windows=1, early_wins=[])
        trials = dict(planned=5, excluded=1, evaluations=4, unique=3, arms=6, verified_prefix=5, divergent_prefix=1)
        details = dict(counts={}, comparable=0, interval95=None, delta=None)
        forks = dict(stage="intervention", by_action={str(a): details for a in range(1, 8)},
                     trials=trials, parent=dict(manifest="id", status="complete"))
        rendered = "\\n".join(C.action_tables([report, forks]))
        self.assertEqual(rendered.count("ACTION7"), 3)
        self.assertIn("无可比", rendered)
        self.assertIn("排除 1", rendered)

    def test_queue_clock_cannot_substitute_another_order_or_incomplete_tail(self):
        (self.root/"checks").mkdir()
        games = ["short", "long", "same"]
        order = ["long", "same", "short"]
        stamp = self.save("checks/schedule.json", dict(policy="longest_processing_time_first",
                          elapsed_ns={"short": 11, "same": 90, "long": 90}, order=order))

        def check(plan, completed):
            self.save("checks/dispatch.json", dict(decisions=[dict(start=plan[:2]), dict(start=plan[2:])],
                                                  completed=completed))
            C.verify_launch_schedule(self.root, games, stamp)

        check(order, games)
        self.assertRaises(ValueError, check, order, games[:-1])
        self.assertRaises(ValueError, check, games, games)
        self.assertRaises(ValueError, check, ["same", "long", "short"], games)
        self.assertRaises(ValueError, C.verify_launch_schedule, self.root, games, "0"*64)

    def test_public_reader_requires_every_raw_ledger(self):
        from unittest.mock import patch
        from scripts.v22_receipts import receipt_evidence
        from scripts.v22_phase_contract import availability_at, contract_at, projection_at
        strict = contract_at(self.older)
        projected = projection_at(self.older)
        available = availability_at(self.older)
        sealed = b'def receipt_evidence(' in C.git("show", self.older+":scripts/v22_receipts.py")

        def export(path):
            path.mkdir(parents=True)
            step = dict(action=[1, -1, -1], boundary="terminal", comparisons={}, refused=[])
            (path/"steps.json").write_text(json.dumps([step]))
            for name in ("uses", "handoffs", "deletions", "law_history"):
                (path/(name+".json")).write_text("[]")
            return receipt_evidence(path)

        games = [f"fixture{i}" for i in range(25)]
        launch = dict(commit=self.older, budget=50)
        from scripts.v22_fibre_contract import contract_at as method_protocol_at
        if method_protocol_at(self.older)==8:
            launch["fibre_invention_version"] = 1
        from scripts import v22_step_contract, v22_unified_search
        from scripts.v22_phase_contract import _source
        if v22_step_contract.supplied(self.older):
            launch["step_review_version"] = 1
        if version := v22_unified_search.supplied(self.older):
            source = _source(self.older, True)[-1]
            launch.update(launch_build=dict(source_sha256=source), unified_search_version=version,
                          unified_search_build=source, unified_search_mode="full")
        if v22_step_contract.experiments_supplied(self.older):
            launch.update(search_experiment_version=1, search_experiment_mode="full")
        if strict:
            launch["phase_region_version"] = 1
        if projected:
            launch["phase_projection_version"] = 1
        if available:
            launch["phase_availability_version"] = 1
        accounting = patch("scripts.v22_capabilities.launch_accounting", return_value=(False, None, False))
        accounting.start()
        self.addCleanup(accounting.stop)
        self.save("manifest.json", dict(verifier=dict(commit=self.older), games=games, launch=launch))
        (self.root/"checks").mkdir()
        (self.root/"captures").mkdir()
        self.save("captures/collection-start.json", launch)
        rows = []
        for game in games:
            public = self.root/"captures"/game/"public"
            public.mkdir(parents=True)
            summary = dict(game=game, authority=dict(actions=1, withdrawn=0), actions=1,
                           last_prefix="fixture", commitments="fixture")
            if sealed:
                directory = self.root/"checks"/game/"receipts"
                summary.update(receipt_evidence=export(directory))
                (directory/"summary.json").write_text(json.dumps(summary))
            rows.append(dict(game=game, public=str(public), receipts=summary))
        self.save("checks/collection.json", rows)
        self.save("captures/collection-end.json", dict(ending=launch, rows=rows))
        status = dict(summary=dict(games=25, planned_actions=1250, selected=25))

        def inspect(public, out, *, require_native, require_projections, require_modes, strict_regions,
                    strict_projection, strict_availability):
            self.assertIs(strict_regions, strict)
            self.assertIs(strict_projection, projected)
            self.assertIs(strict_availability, available)
            self.assertFalse(require_modes)
            self.assertTrue(require_native and require_projections)
            fixture = dict(rows[games.index(public.parent.name)]["receipts"], receipt_evidence=export(out))
            (out/"summary.json").write_text(json.dumps(fixture))
            return fixture

        seen = []
        with patch("scripts.v22_receipts.inspect", side_effect=inspect) as fake:
            C.public_batch(self.root, "public50", status, lambda tasks, facets, **kw: seen.extend(tasks),
                           self.root/"observed")
            self.assertEqual(fake.call_count, 25)
            self.assertEqual(seen.count(2), 25)
            self.assertNotIn(14, seen)
            self.assertNotIn(9, seen)
            if sealed:
                changed = self.root/"checks"/games[0]/"receipts"/"deletions.json"
                changed.write_text("[] ")
                with self.assertRaisesRegex(ValueError, "changed observation"):
                    C.public_batch(self.root, "public50", status, None, self.root/"replaced")
            self.save("checks/collection.json", rows[:-1])
            with self.assertRaises(ValueError):
                C.public_batch(self.root, "public50", status, None, self.root/"incomplete")
