import unittest

from scripts.v19_action_category import action_category, category_report, checked_category, partition, verify_category_views


class ActionCategoryTests(unittest.TestCase):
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
