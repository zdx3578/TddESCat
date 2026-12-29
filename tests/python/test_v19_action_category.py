import unittest

from scripts.v19_action_category import action_category, category_report, checked_category, partition, verify_category_views


class ActionCategoryTests(unittest.TestCase):
    def test_policy_absence_reopens_both_originals_before_every_use(self):
        from hashlib import sha256
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.v14_public_validation import empty_policy_source, prior_policy_input

        def unexpected(_):
            self.fail("Unneeded full decision decode")

        for record in ({}, {"policy": None}):
            with self.subTest(record=record), TemporaryDirectory() as directory:
                root = Path(directory)
                source = root/"events/e.json"
                decision = root/"decisions/c.json"
                source.parent.mkdir()
                decision.parent.mkdir()
                raw = json.dumps(record).encode()
                decision.write_bytes(raw)
                digest = sha256(raw).hexdigest()
                previous = dict(event_id="e", command_ref="c", action=dict(id=6),
                                dispatch=dict(decision_sha256=digest))
                event_bytes = json.dumps(previous).encode()
                source.write_bytes(event_bytes)
                event_digest = sha256(event_bytes).hexdigest()
                absence = empty_policy_source(previous, record, digest)

                def confirmed(event=previous, sha=event_digest):
                    return prior_policy_input(root, event, absence, lambda _: (event, {}),
                                              unexpected, descriptor_sha256=sha)

                self.assertEqual(confirmed(), {})
                # Even a cached receipt for the same key cannot authorize changed bytes.
                for path, original in ((source, event_bytes), (decision, raw)):
                    for invalid in (b"", original+b" ", b"{", b'{"policy":{"goal_plan":{"rank":1}}}'):
                        path.write_bytes(invalid)
                        self.assertRaisesRegex(ValueError, "Prior goal source", confirmed)
                    path.unlink()
                    self.assertRaises(FileNotFoundError, confirmed)
                    swapped = path.with_suffix(".other")
                    swapped.write_bytes(original)
                    path.symlink_to(swapped)
                    self.assertRaises(OSError, confirmed)
                    path.unlink()
                    path.write_bytes(original)
                    self.assertEqual(confirmed(), {})

                altered = dict(previous, dispatch=dict(decision_sha256="1"*64))
                changed = json.dumps(altered).encode()
                source.write_bytes(changed)
                self.assertRaisesRegex(ValueError, "Prior goal source", confirmed, altered, sha256(changed).hexdigest())
                legacy = dict(previous)
                del legacy["dispatch"]
                source.write_bytes(json.dumps(legacy).encode())
                self.assertEqual(confirmed(legacy, sha256(source.read_bytes()).hexdigest()), {})
                # RESET severs the predecessor regardless of a cached prior fact.
                source.unlink()
                decision.unlink()
                self.assertEqual(confirmed(dict(previous, action=dict(id=0))), {})

    def test_previous_goal_validation_is_unchanged_for_missing_or_null_policy(self):
        from scripts.v14_control_qualification import checked_goal_recheck

        for prior in ({}, dict(policy=None)):
            self.assertIsNone(checked_goal_recheck({}, {}, {}, {}, prior, {}))
            for invalid in (dict(public_goal_recheck={}), dict(policy=dict(prepared_goal="changed")),
                            dict(task_arbitration=dict(candidates=[dict(goal_continuation=True)]))):
                self.assertRaisesRegex(ValueError, "no original confirmed preparation",
                                       checked_goal_recheck, invalid, {}, {}, {}, prior, {})


    def test_policy_absence_is_bound_to_one_confirmed_decision(self):
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.v14_public_validation import empty_policy_source, prior_policy_input

        def fail_read(_):
            self.fail("Unexpected full decision lookup")

        with TemporaryDirectory() as folder:
            root = Path(folder)
            name = root / "decisions" / "c1.json"
            name.parent.mkdir()
            raw = b'{"policy":null,"before_ref":"p"}'
            name.write_bytes(raw)
            digest = sha256(raw).hexdigest()
            previous = dict(event_id="e1", command_ref="c1", action=dict(id=6))
            sources = {"e1": (previous, {})}
            receipt = sources.__getitem__
            empty = empty_policy_source(previous, dict(policy=None), digest)
            self.assertEqual(empty, ("e1", "c1", digest))
            self.assertEqual(empty_policy_source(previous, {}, digest), empty)
            self.assertEqual(prior_policy_input(root, previous, empty, receipt, fail_read), {})
            for change in (dict(event_id="e2"), dict(command_ref="c2"), dict(response_blob="wrong")):
                with self.assertRaisesRegex(ValueError, "Prior goal source"):
                    prior_policy_input(root, dict(previous, **change), empty, receipt, fail_read)
            name.write_bytes(raw + b" ")
            with self.assertRaisesRegex(ValueError, "Prior goal source"):
                prior_policy_input(root, previous, empty, receipt, fail_read)
            name.unlink()
            with self.assertRaises(FileNotFoundError):
                prior_policy_input(root, previous, empty, receipt, fail_read)
            swapped = name.with_suffix(".copy")
            swapped.write_bytes(raw)
            name.symlink_to(swapped)
            with self.assertRaises(OSError):
                prior_policy_input(root, previous, empty, receipt, fail_read)
            reset = dict(previous, action=dict(id=0))
            self.assertEqual(prior_policy_input(root, reset, empty, fail_read, fail_read), {})

    def test_policy_without_goal_still_reaches_the_binding_check(self):
        from scripts.v14_public_validation import empty_policy_source, prior_policy_input

        for policy in ({}, dict(steps=[1]), dict(goal_plan=None), dict(goal_plan=dict(rank=1))):
            previous = dict(event_id="e1", command_ref="c1", action=dict(id=2))
            decision = dict(policy=policy, task_arbitration=dict(choice=dict(question="q")))
            reads = []

            def original(ref):
                reads.append(ref)
                return decision

            empty = empty_policy_source(previous, decision, "a" * 64)
            self.assertIsNone(empty)
            self.assertIs(prior_policy_input(None, previous, empty, None, original), decision)
            self.assertEqual(reads, ["e1"])

    def test_category_projection_not_used_to_replace_a_full_audit(self):
        from scripts.v14_public_validation import audit_game

        for options in ({}, dict(window_snapshot={}), dict(window_summary=True),
                        dict(window_snapshot={}, window_summary=True, archive_windows=True)):
            with self.assertRaisesRegex(ValueError, "Only a category summary"):
                audit_game(None, "game", category_only=True, **options)

    def test_window_projection_keeps_occurrences_coverage_and_preservation_proofs(self):
        from scripts.v14_public_diagnosis_audit import checked_preservation_proposals, digest
        from scripts.v14_public_validation import category_offers
        from scripts.v14_public_windows import action_coverage

        choice = dict(action=dict(id=1), question="chosen", ready=True, control=True, source="public_goal")
        grant = dict(mode="adopt", scope="branch", grant="witness")
        alt = dict(action=dict(id=2), question="q", ready=True, control=True, source="effect_discrimination",
                   control_use=grant, subject=["long", "comparison"], comparison_domain=dict(target=["x"]))
        same_goal = dict(alt, question="same", source="public_goal", subject=["goal"])
        blocked = dict(alt, action=dict(id=3), question="blocked", ready=False)
        original = [choice, alt, same_goal, blocked, dict(alt)]
        projected = category_offers(original)
        self.assertEqual([o["question"] for o in projected], ["chosen", "q", "same", "blocked", "q"])
        self.assertNotIn("comparison_domain", projected[1])
        self.assertNotIn("subject", projected[1])
        self.assertEqual(projected[2]["subject"], ["goal"])
        self.assertIn("comparison_domain", original[1])

        use = dict(scope="grant", definition=dict(target=dict(goal="goal"), context="task"))
        answer = dict(participation="dispatch", status="supported", scope_conflict=False,
                      source_outside=True, result=dict(preparation="proven"), group="branch")
        audit = dict(before=dict(uses=[dict(question="chosen", control_use=use)]),
                     controls=[dict(receipt=answer, verified=True)], role_withdrawals=[],
                     verified_grants=[dict(question="q")])
        observation = dict(before=dict(available_actions=[1, 2, 3]), after=dict(state="WIN"), phases=[])
        action = dict(event="e", before="prior", receipt=dict(action=choice["action"], public=observation))
        needs = [dict(question="q", action=alt["action"], scope="branch", grant="witness")]
        problem = dict(cohort=digest(["goal", digest("task"), needs]), goal="goal", context=digest("task"),
                       needs=needs, status="await_readable_menu", cover=None,
                       strategies=[dict(event="e", action=choice["action"], scope="grant", group="branch", menu=None)])
        body = dict(phase="settled", frozen=True, proposals=[], pending_requests=[],
                    preservation_problems=[problem], preservation_retirements=[])

        def verify(offers):
            arb = dict(candidates=offers, ranking_verified=True, choice=choice,
                       ranking_ready=[p["question"] for p in offers])
            rows = [dict(action, audit=dict(audit, arbitration=arb))]
            return action_coverage(rows), checked_preservation_proposals(rows, body, {"e"}, {})

        expected = verify(original)
        self.assertEqual(expected[0][3]["frozen_ready_bindings"], 0)
        self.assertEqual(verify(projected), expected)
        with self.assertRaisesRegex(ValueError, "Preservation diagnosis"):
            verify([p for p in projected if p["question"] != "q"])

    def test_progress_distinguishes_completed_receipts_and_failed_attempts(self):
        from io import StringIO
        import json
        from pathlib import Path
        from scripts.v14_public_validation import CategoryProgress

        stream = StringIO()
        progress = CategoryProgress(stream, Path("public"))
        head = dict(sequence=3, event="e3", manifest="receipt-source")
        progress.scope("game", head, 3, 2)
        for n, action in enumerate((0, 6), start=1):
            event = dict(event_id=f"e{n}", action=dict(id=action), command_ref=f"c{n}", sequence=n,
                         before_ref="e1" if n == 2 else None)
            progress.begin(event["event_id"])
            progress.verified(event, dict(response_sha256=str(n)), "d" if action else None,
                              "c" if action else None, None)
        progress.begin("e3")
        try:
            raise ValueError("first damaged source")
        except ValueError as exc:
            progress.failed(exc)

        rows = list(map(json.loads, stream.getvalue().splitlines()))
        checks = [r for r in rows if r["stage"] == "event_checked"]
        self.assertEqual([(r["event"], r["command"], r["checked_events"], r["checked_actions"]) for r in checks],
                         [("e1", "c1", 1, 0), ("e2", "c2", 2, 1)])
        self.assertEqual([r["source"]["response_sha256"] for r in checks], ["1", "2"])
        self.assertTrue(all(r["event_elapsed_ns"] >= 0 and r["peak_rss_kib"] > 0 for r in checks))
        failure = rows[-1]
        self.assertEqual((failure["stage"], failure["event"], failure["error"]), ("failed", "e3", "ValueError"))
        self.assertEqual((failure["checked_events"], failure["events"]), (2, 3))
        self.assertEqual((failure["checked_actions"], failure["actions"]), (1, 2))
        self.assertEqual(failure["through"], head)

    def test_category_progress_is_external_exclusive_and_does_not_change_output(self):
        from contextlib import redirect_stderr
        from hashlib import sha256
        from io import StringIO
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from scripts.v14_public_validation import main

        with TemporaryDirectory() as folder:
            root = Path(folder)
            public = root / "public"
            public.mkdir()
            output = root / "categories.json"
            progress = root / "measurements.jsonl"
            command = ["audit", "action-categories", "--public", str(public), "--output", str(output)]

            def run(*extra):
                with patch("sys.argv", command + list(map(str, extra))):
                    return main()

            with patch("scripts.v14_public_windows.public_action_window_report",
                       return_value={"audit_status": "audited_prefix"}) as windows, \
                    patch("scripts.v19_action_category.public_action_categories", return_value={"events": [1, 2]}):
                self.assertEqual(run(), 0)
                expected = output.read_bytes()
                self.assertFalse(progress.exists())
                self.assertEqual(run("--audit-progress", progress), 0)
                self.assertEqual(output.read_bytes(), expected)
                rows = list(map(json.loads, progress.read_text().splitlines()))
                self.assertEqual(rows[-1]["report_sha256"], sha256(expected).hexdigest())
                self.assertTrue(windows.call_args.args[1].keywords["category_only"])
                with self.assertRaises(FileExistsError):
                    run("--audit-progress", progress)
                for forbidden in (public / "progress.jsonl", output):
                    with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                        run("--audit-progress", forbidden)
                self.assertEqual(windows.call_count, 2)
                failure = root / "failure.jsonl"
                windows.side_effect = ValueError("bad receipt")
                with self.assertRaisesRegex(ValueError, "bad receipt"):
                    run("--audit-progress", failure)
                final = json.loads(failure.read_text().splitlines()[-1])
                self.assertEqual((final["stage"], final["during"], final["detail"]), ("failed", "snapshot", "bad receipt"))
                self.assertIsNone(final["actions"])
                self.assertEqual(output.read_bytes(), expected)

    def test_independent_progress_check_reopens_each_event_and_rejects_crossed_sources(self):
        from hashlib import sha256
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.v14_public_validation import CategoryProgress
        from tests.bench.v22_action_category_progress import aggregate

        with TemporaryDirectory() as folder:
            root = Path(folder)
            public, log, report, old = (root / name for name in ("public", "measures", "new", "old"))
            for name in ("learning", "events", "commands", "decisions", "checks", "blobs"):
                (public / name).mkdir(parents=True)
            (public / "learning/session.json").write_text('{"public_goal_plan_version":3}')
            head = dict(event="e-0000000000000000-c000000006", sequence=6)
            raw_head = json.dumps(head).encode()
            head["manifest"] = sha256(raw_head).hexdigest()
            (public / "blobs" / head["manifest"]).write_bytes(raw_head)
            observations = []
            previous = None
            with log.open("w") as stream:
                track = CategoryProgress(stream, public)
                track.scope("case", head, 6, 4)
                for i, action_id in enumerate((0, 6, 2, 1, 0, 7), 1):
                    command = f"c{i:09}"
                    ref = "e-0000000000000000-" + command
                    track.begin(ref)
                    filename = command + ".json"
                    payload = str(i).encode()
                    key = sha256(payload).hexdigest()
                    (public / "blobs" / key).write_bytes(payload)
                    common = dict(event_id=ref, sequence=i, request_sha256=key, response_blob=key,
                                  before_ref=previous, completion="confirmed")
                    sent = dict(common, command_id=command, request_body=str(i))
                    (public / "commands" / filename).write_text(json.dumps(sent))
                    action = dict(id=6, x=23, y=12) if action_id == 6 else dict(id=action_id)
                    event = dict(common, action=action, command_ref=command,
                                 version_refs=dict(game="case"), frame_count=1)
                    descriptor = json.dumps(event).encode()
                    (public / "events" / (ref + ".json")).write_bytes(descriptor)
                    source = dict(event=ref, descriptor_sha256=sha256(descriptor).hexdigest(),
                                  command=command, request_sha256=key, response_sha256=key, frames=1)
                    decision_hash = check_hash = None
                    if action_id:
                        raw = b'{"policy":{}}' if i == 3 else b'{"policy":null}'
                        (public / "decisions" / filename).write_bytes(raw)
                        (public / "checks" / filename).write_bytes(payload)
                        decision_hash, check_hash = sha256(raw).hexdigest(), key
                        observations.append(dict(source=previous, target=ref,
                                                 command=[action_id, action.get("x", -1), action.get("y", -1)]))
                    track.verified(event, source, decision_hash, check_hash,
                                   {3: "verified_absence", 4: "full_decision"}.get(i))
                    previous = ref
                track.record("cross_event_checks")
                track.record("categories", audit_status="audited_prefix")
                obj = dict(scope="audited_public_prefix", game="case", through=head, resets=2,
                           read_only_categories=dict(observations=observations))
                report.write_text(json.dumps(obj))
                old.write_bytes(report.read_bytes())
                track.record("report_written", report_sha256=sha256(report.read_bytes()).hexdigest())

            from scripts.v21_collect import arguments
            from tests.bench.v22_action_category_progress import measured_run
            folder = root/"checked"
            folder.mkdir()
            category = "action-categories"
            argv = arguments(category, "case", root, folder, public=public, seal=dict(category_progress_version=1))
            self.assertNotIn("--audit-progress", arguments(category, "case", root, folder, public=public))
            self.assertNotIn("--audit-progress", arguments("windows", "case", root, folder,
                                                          public=public, seal=dict(category_progress_version=1)))
            (folder/(category+".json")).write_bytes(report.read_bytes())
            (folder/(category+".progress.jsonl")).write_bytes(log.read_bytes())
            command = folder/(category+".command.json")
            bound = dict(returncode=0, argv=argv, start_ns=1, end_ns=10**14)
            command.write_text(json.dumps(bound))
            measured = measured_run(public, folder, "case")
            self.assertEqual(measured["progress_sha256"], sha256(log.read_bytes()).hexdigest())
            self.assertRaises(ValueError, measured_run, public, folder, "different")
            from shutil import copytree
            moved = root/"relocated"
            copytree(public, moved/"prefix")
            copytree(folder, moved/"checks")
            self.assertEqual(measured_run(moved/"prefix", moved/"checks", "case", recorded=(public, folder)), measured)
            self.assertRaises(ValueError, measured_run, moved/"prefix", moved/"checks", "case")
            (moved/"prefix"/"checks/c000000002.json").write_bytes(b"foreign")
            self.assertRaises(ValueError, measured_run, moved/"prefix", moved/"checks", "case",
                              recorded=(public, folder))
            for changed in (dict(returncode=1), dict(argv=argv[:-2]), dict(end_ns=2)):
                command.write_text(json.dumps(dict(bound, **changed)))
                self.assertRaises(ValueError, measured_run, public, folder, "case")
            case = public, log, report, old
            result = aggregate([case])
            self.assertEqual(measured, dict(result["cases"][0], progress_sha256=sha256(log.read_bytes()).hexdigest()))
            self.assertEqual((result["events"], result["actions"]), (6, 4))
            self.assertEqual(result["cases"][0]["prior_lookups"], {"verified_absence": 1, "full_decision": 1})
            with self.assertRaisesRegex(ValueError, "Repeated"):
                aggregate([case, case])
            with self.assertRaisesRegex(ValueError, "own reference"):
                aggregate([(public, log, report, report)])
            rows = log.read_text().splitlines(keepends=True)
            for damaged in (rows[:-1], rows[:4] + rows[6:], rows[:5] + [rows[7]] + rows[6:],
                            rows[:3] + [json.dumps(dict(json.loads(rows[3]), event_elapsed_ns=-1)) + "\n"] + rows[4:],
                            [line.replace("verified_absence", "full_decision") for line in rows],
                            [line.replace('"checked_actions":4', '"checked_actions":3') for line in rows]):
                log.write_text("".join(damaged))
                with self.assertRaises(ValueError):
                    aggregate([case])
            log.write_text("".join(rows))
            check = public / "checks/c000000002.json"
            backup = check.with_suffix(".bak")
            check.rename(backup)
            check.symlink_to(backup)
            with self.assertRaisesRegex(ValueError, "redirected source"):
                aggregate([case])
            check.unlink()
            backup.rename(check)
            (public / "checks/c000000002.json").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "check_sha256"):
                aggregate([case])
            old.write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "reports differ"):
                aggregate([case])

    def test_only_last_committed_settled_revision_closes_a_learning_window(self):
        from copy import deepcopy
        from scripts.v14_public_windows import verify_terminal_diagnoses

        category = dict(target="e", command=[1, -1, -1], status="initial", phases=1)
        action = dict(event="e", audit=dict(recursive_discovery=dict(category=category), effect_query_checks=[]))
        discovery = dict(action_category=category_report([category]), effect_queries=dict(per_action=[0]))
        last = dict(phase="settled", record="r", adjudicated=["e"], discovery=discovery,
                    missing_interventions=[], phase_observation_mismatches=[])
        diagnosis = dict(state="committed", adjudicated=["e"], revisions=[dict(phase="cognitive_timeout"), last],
                         awaiting_ingestion=[], awaiting_adjudication=[])
        window = dict(end=1, runtime_diagnosis=diagnosis, actions=[action], action_category=discovery["action_category"])
        report = dict(windows=[window], origin=dict(final_verdicts=1))
        self.assertEqual(verify_terminal_diagnoses(report, 5)["settled_windows"][0]["record"], "r")
        for mutate in (lambda w: w.pop("runtime_diagnosis"),
                       lambda w: w["runtime_diagnosis"].update(state="missing"),
                       lambda w: w["runtime_diagnosis"]["revisions"].clear(),
                       lambda w: w["runtime_diagnosis"]["revisions"][-1].update(phase="cognitive_timeout"),
                       lambda w: w["runtime_diagnosis"]["revisions"][-1].update(missing_interventions=["e"]),
                       lambda w: w["runtime_diagnosis"]["revisions"][-1].update(phase_observation_mismatches=["e"]),
                       lambda w: w["runtime_diagnosis"]["revisions"][-1].pop("discovery"),
                       lambda w: w["actions"][0]["audit"]["recursive_discovery"].clear()):
            altered = deepcopy(report)
            mutate(altered["windows"][0])
            with self.assertRaises(ValueError):
                verify_terminal_diagnoses(altered, 5)

    def test_window_preserves_every_original_query_and_its_answer(self):
        from scripts.v14_public_diagnosis_audit import checked_effect_query_table

        rows = [dict(query_ref="a", status="supported", value=1), dict(query_ref="b", status="refuted")]
        audit = dict(effect_query_checks=rows)
        checked_effect_query_table(dict(effect_queries=rows), audit)
        for altered in (rows[::-1], rows[:1], [rows[0], rows[0]], [dict(rows[0], value=True), rows[1]],
                        dict(count=2), None):
            with self.assertRaises(ValueError):
                checked_effect_query_table(dict(effect_queries=altered), audit)

    def test_window_reference_is_bound_to_the_verified_check_and_ordinal(self):
        from scripts.v14_public_diagnosis_audit import checked_effect_query_table
        from scripts.v19_discovery import discovery_window_report

        action = dict(command="c", event="e", receipt=dict(check_sha256="a" * 64))
        audit = dict(effect_query_checks=[dict(status="unknown")])
        ref = dict(version=1, check="a" * 64, field="effect_query_checks", count=1)
        row = dict(command="c", event="e", check=ref["check"], effect_query_ref=ref,
                   discovery=dict(category=dict(target="e", command=[1, -1, -1], status="initial", phases=1)))
        def resolve(record):
            return checked_effect_query_table(record, audit, action=action, reference_version=1)
        answers = resolve(row)
        self.assertIs(answers, audit["effect_query_checks"])
        body = dict(interventions=[row], preservation_problems=[],
                    discovery=dict(learning="insufficient_sources", sources=[], methods=[]))
        report = discovery_window_report(body, checked_answers={"e": answers})
        self.assertEqual(report["effect_queries"], dict(per_action=[1], total=1, status={"unknown": 1}))
        self.assertNotIn("effect_queries", discovery_window_report(body, checked_answers={}))
        for change in (dict(count=True), dict(count=0), dict(check="b"*64), dict(version=2),
                       dict(field="coverage"), dict(extra=False)):
            with self.assertRaises(ValueError):
                resolve(dict(row, effect_query_ref={**ref, **change}))
        for change in (dict(event="f"), dict(command="d"), dict(check="b"*64), dict(effect_queries=answers),
                       dict(effect_query_ref=None)):
            with self.assertRaises(ValueError):
                resolve({**row, **change})
        with self.assertRaises(ValueError):
            checked_effect_query_table(row, audit)

    def test_spatial_refinement_needs_a_real_collision_and_a_pre_action_difference(self):
        rows = [dict(event=str(i+1), before=str(i), command=[1+i%2, -1, -1], summary="base",
                     detail=d, spatial="same") for i, d in enumerate(["x", "a", "x", "b"])]
        self.assertEqual(partition(rows)["status"], "fixed_conflict")
        self.assertEqual(partition(rows, extended=True)["status"], "insufficient_reads")
        rows[3]["spatial"] = "after"
        self.assertNotIn("class_id", partition(rows, extended=True))
        rows[2]["spatial"] = "before"
        self.assertEqual(partition(rows, extended=True)["columns"], [dict(lag=0, field="spatial")])
        rows[2]["command"] = [3, -1, -1]
        self.assertEqual(partition(rows, extended=True)["columns"], [dict(lag=0, field="command")])

    def test_null_category_cannot_disappear_from_a_paid_step(self):
        from scripts.v19_discovery import checked_discovery_step

        with self.assertRaisesRegex(ValueError, "Unregistered action category"):
            checked_discovery_step({}, {"action_category": None}, {}, {}, 5, receipt=lambda ref: None)

    def test_reopen_matches_window_boundaries_runtime_and_julia_in_order(self):
        from copy import deepcopy

        rows = [dict(target=str(i), command=[1, -1, -1], phases=1, status="initial" if i == 0 else "new_input")
                for i in range(6)]
        windows = [dict(start=a+1, end=b, discovery=dict(action_category=category_report(rows[a:b])))
                   for a, b in [(0, 5), (5, 6)]]
        replay = [dict(interventions=[dict(category=r) for r in group]) for group in (rows[:5], rows[5:])]
        summary = dict(actual_actions=6, recursive_discovery=[dict(category=r) for r in rows],
                       action_category=category_report(rows), read_only_categories=category_report(rows),
                       window_verification=dict(windows=windows), read_only_discovery=dict(windows=replay))
        result = verify_category_views(summary)
        self.assertEqual(result["runtime"], dict(matched=6, work_limit=[]))
        self.assertEqual(result["windows"], 2)
        self.assertEqual(result["julia_replay"], result["runtime"])
        for change in (lambda s: s["recursive_discovery"].pop(),
                       lambda s: s["read_only_discovery"]["windows"][0]["interventions"].reverse(),
                       lambda s: s["window_verification"]["windows"].pop(),
                       lambda s: s["window_verification"]["windows"][1].update(start=5),
                       lambda s: s["window_verification"]["windows"][1]["discovery"].clear(),
                       lambda s: s["action_category"].update(actions=5)):
            altered = deepcopy(summary)
            change(altered)
            with self.assertRaises(ValueError):
                verify_category_views(altered)
        archival = dict(actual_actions=6, read_only_categories=category_report(rows))
        self.assertEqual(verify_category_views(archival), dict(recorded=0, projected=6))
        with self.assertRaises(ValueError):
            verify_category_views(dict(archival, learning_discovery_version=5))

    def test_unfinished_split_remains_unresolved_even_if_replay_solves_it(self):
        first = dict(target="a", detail="x", command=[2, -1, -1], phases=1, status="new_input")
        shared = dict(target="b", detail="y", command=[2, -1, -1], phases=1, events=["a", "b"])
        second = dict(shared, status="refined", class_id="solved", columns=["command"], key=[1])
        pending = dict(shared, status="work_limit", conflict=["a", "b"])
        for row in (pending, dict(pending, class_id="solved"), dict(pending, conflict=["b", "a"])):
            summary = dict(actual_actions=2, recursive_discovery=[dict(category=r) for r in (first, row)],
                           action_category=category_report([first, row]), read_only_categories=category_report([first, second]))
            if row is pending:
                self.assertEqual(verify_category_views(summary)["runtime"], dict(matched=1, work_limit=["b"]))
            else:
                with self.assertRaises(ValueError):
                    verify_category_views(summary)

    def test_readout_equivalence_does_not_identify_occurrences(self):
        rows = [dict(before=str(i), event=str(i+1), command=[a, -1, -1], summary=s, detail=s)
                for i, (a, s) in enumerate([(1, "a"), (2, "b")]*2)]
        first = partition(rows[:2])
        match = partition(rows)
        self.assertEqual(first["class_id"], match["class_id"])
        self.assertNotEqual(first["path"], match["path"])
        rows[3]["detail"] = "other"
        self.assertEqual(partition(rows)["conflict"], ["2", "4"])
        rows[2]["command"] = [4, -1, -1]
        self.assertEqual(partition(rows)["columns"], [dict(field="command", lag=0)])
        with self.assertRaises(ValueError):
            partition(rows[::2])

    def test_intermediate_phases_coordinates_and_isolation(self):
        raw = dict(game_id="case", guid="run", levels_completed=0, state="NOT_FINISHED", available_actions=[6, 7])
        earlier = dict(event_id="start", action={"id": 0})
        event = dict(event_id="end", before_ref="start", action=dict(id=6, x=4, y=5))
        receipt = {"start": (earlier, dict(raw, frame=[[[0]]])),
                   "end": (event, dict(raw, frame=[[[1]], [[0]]]))}.__getitem__
        row = action_category(event, receipt, "u")
        check = dict(action_category=row, action_object_unit=dict(initial=dict(unit="u")))
        self.assertEqual(checked_category(event, receipt, check)["status"], "initial")
        self.assertEqual(category_report([row])["by_command"], {"6:4:5": 1})
        self.assertEqual(row["phases"], 2)
        receipt("end")[1]["frame"][0] = [[0]]
        with self.assertRaises(ValueError):
            checked_category(event, receipt, check)
        event["action"] = dict(id=7)
        self.assertEqual(action_category(event, receipt, "u")["status"], "isolated")

    def test_prefix_cannot_be_promoted_or_silently_lose_steps(self):
        from unittest.mock import patch
        from scripts.v19_action_category import compact_windows

        report = dict(audit_status="audited_prefix", game="case", audited_head={}, action_coverage={},
                      supervision=dict(launch_identity="verified", implementation_commit="commit",
                                       solver_source_sha256="source", config_sha256="config"),
                      confirmed_resets=[], confirmed_ordinary=1, independent_audit=dict(win=False, state="NOT_FINISHED"),
                      origin=dict(receipts=1), windows=[dict(start=1, end=1, actions=[
                          dict(event="r", sequence=1, step=1, response="sha", receipt=dict(action=dict(id=2)), audit={})])])
        row = dict(unit="u", target="r", command=[2, -1, -1], phases=1, status="initial")
        with patch("scripts.v19_action_category.project_categories", return_value=category_report([row])):
            before = compact_windows(None, report)
            self.assertEqual(before["recorded_categories"], 0)
            self.assertEqual(before["scope"], "audited_public_prefix")
            from scripts.v19_action_category import public_action_categories
            categories = public_action_categories(None, report)
            self.assertEqual(categories["action_coverage"]["ACTION6"]["predecessors"], 0)
            self.assertNotIn("context_experiments", categories)
            audit = report["windows"][0]["actions"][0]["audit"]
            audit["recursive_discovery"] = dict(category=row)
            self.assertEqual(compact_windows(None, report)["recorded_categories"], 1)
            audit["recursive_discovery"]["category"] = dict(row, phases=2)
            with self.assertRaises(ValueError):
                compact_windows(None, report)
            with self.assertRaises(ValueError):
                compact_windows(None, dict(report, confirmed_ordinary=2))
            with self.assertRaises(ValueError):
                compact_windows(None, dict(report, audit_status="raw_receipts"))

    def test_terminal_requires_category_for_every_action(self):
        from unittest.mock import patch
        from scripts.v14_public_validation import publish_v19_report

        with patch("scripts.v14_public_windows.verify_capture_windows", return_value={"recorded_categories": 4}):
            with self.assertRaises(ValueError):
                publish_v19_report(dict(summary=dict(actual_actions=5)), None)
