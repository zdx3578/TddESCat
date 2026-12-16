import unittest

from scripts.v19_action_category import action_category, category_report, checked_category, partition


class ActionCategoryTests(unittest.TestCase):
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

        report = dict(audit_status="audited_prefix", game="case", audited_head={},
                      supervision=dict(launch_identity="verified", implementation_commit="commit",
                                       solver_source_sha256="source", config_sha256="config"),
                      confirmed_resets=[], confirmed_ordinary=1, independent_audit=dict(win=False, state="NOT_FINISHED"),
                      origin=dict(receipts=1), windows=[dict(start=1, end=1, actions=[
                          dict(event="r", sequence=1, step=1, response="sha", audit={})])])
        row = dict(unit="u", command=[2, -1, -1], phases=1, status="initial")
        with patch("scripts.v19_action_category.project_categories", return_value=category_report([row])):
            before = compact_windows(None, report)
            self.assertEqual(before["recorded_categories"], 0)
            self.assertEqual(before["scope"], "audited_public_prefix")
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

    def test_ledger_projection_counts_opportunities_separately_from_confirmations(self):
        from unittest.mock import patch
        from scripts.v19_action_category import public_action_categories

        raw = dict(before=dict(available_actions=[1, 6]), phases=[dict(changed=1)])
        event = dict(before="start", sequence=2, event="click", response="sha",
                     evidence=dict(action=dict(id=6, x=4, y=5), public=raw))
        snapshot = dict(committed_counts_match=True, confirmed_actions=[event], confirmed="click",
                        confirmed_resets=[dict(event="start", sequence=1, response="s")],
                        receipt_verification=dict(receipts=2, sealed_dispatches=1, final_verdicts=0))
        view = category_report([dict(target="click", command=[6, 4, 5], phases=1, status="initial")])
        with (patch("scripts.v14_public_prefix.live_cognitive_progress", return_value=snapshot),
              patch("scripts.v14_public_windows.original_run_status", return_value={}),
              patch("scripts.v19_action_category.project_categories", return_value=view)):
            result = public_action_categories(None)
            self.assertEqual(result["scope"], "read_only_confirmed_actions")
            self.assertEqual(result["receipt_verification"]["final_verdicts"], 0)
            coverage = result["action_coverage"]
            self.assertEqual(coverage["ACTION1"]["unvisited"], 1)
            self.assertEqual(coverage["ACTION6"]["dispatched"], 1)
            self.assertEqual(coverage["ACTION6"]["unvisited"], 4095)
            self.assertEqual(coverage["ACTION7"]["predecessors"], 0)
            event["evidence"]["action"]["x"] = 3
            with self.assertRaises(ValueError):
                public_action_categories(None)
            snapshot["receipt_verification"]["sealed_dispatches"] = 0
            with self.assertRaises(ValueError):
                public_action_categories(None)
