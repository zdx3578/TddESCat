"""Check the step, click, question and history denominators separately."""
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v14_public_prefix import indexed_transient_questions
from scripts.v21_click_readers import (
    affected_regions, bound_commands, dependency_refs, isolated_read, prefix_comparisons, split_windows,
    verify_residuals, window_counts,
)
from tests.python.test_v21_prefix_isolation import fixture


class ReceiptReaders(unittest.TestCase):
    def setUp(self):
        self.action = dict(id=6, x=1, y=0)
        self.event = dict(action=self.action, before_ref="input", event_id="output", response_blob="digest")

    def test_must_bind_each_coordinate_and_source_not_just_the_id(self):
        question = dict(question="q", action=self.action, source="endpoint", before_ref="input", queries=["port"])
        decision = dict(question_contracts=[question])
        row = dict(question, attempted=True, event="output")
        check = dict(question_settlement=dict(event="output", questions=[row]))
        self.assertEqual(bound_commands(decision, check, self.event), {"q": row})
        changes = [dict(action=dict(id=6, x=0, y=1)), dict(action=dict(id=6, x=True, y=0)),
                   dict(action=dict(id=6, x=1)), dict(source="base"), dict(before_ref="older"),
                   dict(queries=[]), dict(attempted=False), dict(event="other")]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                other = deepcopy(check)
                other["question_settlement"]["questions"][0].update(change)
                bound_commands(decision, other, self.event)
        check["question_settlement"]["questions"].append(row)
        with self.assertRaisesRegex(ValueError, "question set"):
            bound_commands(decision, check, self.event)

    def test_effect_footprint_may_be_far_from_the_input(self):
        frame = [[0, 1, 0], [0, 1, 0]]
        final = [[0, 1, 0], [0, 2, 3]]
        effects = [dict(family="change", changed=[[1, 1]], before=[[1, 1, 1]], after=[[1, 1, 2]]),
                   dict(family="appearance", changed=[[2, 1]], before=[], after=[[2, 1, 3]])]
        rows = affected_regions(frame, {"component": {"root": 1}}, effects, final)
        self.assertEqual([r["in_input"] for r in rows], [1, 0])
        self.assertIsNone(affected_regions(frame, {"component": None}, effects, final)[0]["in_input"])
        for patch in (dict(changed=[[-1, 1]]), dict(changed=[[1, 0]]), dict(after=[[1, 1, 3]])):
            with self.assertRaisesRegex(ValueError, "original ordered frames"):
                affected_regions(frame, {"component": None}, [dict(effects[0], **patch)], final)

    def test_residual_survives_a_return_to_the_original_frame(self):
        prior = dict(game_id="g", guid="s", state="NOT_FINISHED", levels_completed=0, frame=[[[0, 1]]],
                     available_actions=[6])
        response = dict(prior, frame=[[[0, 2]], [[0, 1]]])
        qs = indexed_transient_questions(self.event, prior, response)
        self.assertEqual([r["phase"] for r in qs], [0])
        verify_residuals(qs, self.event, prior, response)
        for changed in ([], qs * 2, [dict(qs[0], phase=-1)], [dict(qs[0], event="wrong")]):
            with self.assertRaises(ValueError):
                verify_residuals(changed, self.event, prior, response)

    def test_a_seventh_command_can_be_visible_without_starting_a_trial(self):
        check = dict(action_category=dict(status="isolated", target="output"))
        decision = dict(question_contracts=[])
        phases = [dict(phase=0, from_before=dict(changed=1)), dict(phase=1, from_before=None)]
        with self.assertRaises(ValueError):
            isolated_read(decision, check, self.event, phases)
        event = dict(self.event, action={"id": 7})
        trace = isolated_read(decision, check, event, phases)
        self.assertEqual((trace["changed"], trace["unread"]), ([0], [1]))
        for patch in (dict(repeat_confirmation={"ref": "x"}),
                      dict(effect_comparison=dict(event="output", status="pending")),
                      dict(query_results=[{}])):
            with self.assertRaisesRegex(ValueError, "continuous experiment"):
                isolated_read(decision, dict(check, **patch), event, phases)

    def test_legacy_contrast_reports_both_isolated_receipts_once(self):
        c, row, d, event, prior, response, receipt, pred = fixture(legacy=True, crossing=True)
        c.update(action=event["action"], queries=[], before_ref=event["before_ref"])
        row.update(c, event=event["event_id"], attempted=True, status="resolved",
                   reason="ordered_prefix_contrast_observed")
        check = dict(question_settlement=dict(event=event["event_id"], questions=[row]))
        result, = prefix_comparisons(d, check, event, prior, response, receipt, pred)
        self.assertEqual((result["version"], result["isolated_refs"]), ("legacy", ["b", "e"]))
        row["status"] = "pending"
        with self.assertRaisesRegex(ValueError, "Unconfirmed prefix comparison"):
            prefix_comparisons(d, check, event, prior, response, receipt, pred)

    def test_reference_is_explicit_in_a_hypothesis(self):
        contract = dict(before_ref="input", reads=["e1", "e2"], args=[dict(prior="e3", training=["e2", 3])])
        self.assertEqual(set(dependency_refs(contract)), {"e1", "e2", "e3"})

    def test_windows_cover_paid_steps_once_and_include_the_tail(self):
        rows = [dict(event=f"e{i}", step=i, menu=[1, 6], offered=[1], ready=[1], action=dict(id=1),
                     key=[1, -1, -1], binding="ordinary_command", contrast={"kind": "first_view"},
                     local_effect=i, verdict="L", proposals=0, unresolved=[], offered6=[], ready6=[], control=False,
                     revisits={}, interpretation_withdrawals=0) for i in range(1, 7)]
        windows = split_windows(rows)
        self.assertEqual([(w["first"], w["last"], w["local_effect"]) for w in windows], [(1, 5, 15), (6, 6, 6)])
        self.assertEqual(windows[0]["domains"]["6"]["unselected"], {"not_offered": 5})
        self.assertIsNone(windows[0]["domains"]["1"]["independent_support"])
        for invalid in (rows[1:], rows + [rows[0]], [rows[0], dict(rows[1], event="e1")]):
            with self.assertRaisesRegex(ValueError, "Repeated or missing"):
                split_windows(invalid)


@unittest.skipUnless(os.environ.get("TDDE_CLICK_SHORT") and os.environ.get("TDDE_CLICK_LONG"),
                     "Optional exported read-only campaign reports")
class CampaignReports(unittest.TestCase):
    def setUp(self):
        self.short = json.loads(Path(os.environ["TDDE_CLICK_SHORT"]).read_bytes())
        self.long = json.loads(Path(os.environ["TDDE_CLICK_LONG"]).read_bytes())

    def test_short_denominators_and_disjoint_groups(self):
        self.assertEqual(len({r["game"] for r in self.short}), 25)
        self.assertTrue(all(r["totals"]["ordinary"] == 5 and r["launch_state"] == "FINISHED" for r in self.short))
        for flag, expected in ((True, [18, 90, 9, 69, 375, 31]), (False, [7, 35, 35, 28, 0, 0])):
            rows = [r["totals"] for r in self.short if bool(r["totals"]["local_effect"]) == flag]
            self.assertEqual([len(rows)] + [sum(t[k] for t in rows)
                             for k in ("ordinary", "clicks", "any_unresolved", "local_effect", "proposals")], expected)
        self.assertEqual(sum(r["totals"]["checked"] for r in self.short), 3)
        self.assertEqual(sum(r["totals"]["isolated"] for r in self.short), 1)
        self.assertEqual(sum(r["totals"]["crossed7"] for r in self.short), 0)

    def test_long_overlap_and_history_leak(self):
        ar, bp = self.long
        self.assertEqual([(r["totals"]["ordinary"], r["totals"]["clicks"], len(r["windows"]))
                          for r in self.long], [(96, 45, 20), (220, 194, 44)])
        self.assertEqual(ar["windows"][-1]["ordinary"], 1)
        self.assertEqual(bp["totals"]["verdicts"], {"L": 219, "O": 1})
        self.assertIsNone(bp["trace"][-1]["check_sha256"])
        self.assertEqual([s["step"] for s in ar["trace"] for q in s["prefix_comparisons"] if q["isolated_refs"]], [50])
        self.assertEqual([bp["totals"][k] for k in ("checked", "checked_contracts", "checked_and_pending",
                                                     "unchecked", "crossed7")], [5, 22, 1, 1, 0])
        blocked = bp["trace"][218]["click"]
        self.assertEqual(blocked["unchecked"], ["click_role_unproved"])
        self.assertEqual(blocked["command"], "ACTION6:1:4")

    def test_trace_totals_build_and_provenance(self):
        all_games = self.short + self.long
        self.assertEqual({r["commit"] for r in all_games}, {"4d498f43b093311646c5480eb132ba2accea705c"})
        for r in all_games:
            self.assertEqual(r["windows"], split_windows(r["trace"]))
            self.assertEqual(r["totals"], window_counts(r["trace"]))
            self.assertEqual(r["totals"]["blocked_attempts"], 0)
            for row in r["trace"]:
                if "click" in row:
                    click = row["click"]
                    self.assertIn(click["input"]["screen"], row["ready6"])
                    self.assertTrue(row["check_sha256"] and click["source_ids"] and click["consumers"])
                    self.assertEqual([row["action"][a] for a in ("x", "y")], click["input"]["screen"])
                    self.assertEqual(Counter(r["phase"] for r in click["phases"]),
                                     Counter(range(len(row["phase_changes"]))))


if __name__ == "__main__":
    unittest.main()
