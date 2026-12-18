"""Verified command opportunity, phased comparison and scoped use accounting."""
from collections import Counter
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.v19_control_lineages import control_report
from scripts.v21_command_windows import (
    batch, candidate_index, comparison, effect_counts, layers, link_controls, projected_verdict, split_windows,
)
from scripts.v21_public_progress import dimension_ranges, dimension_windows
from tests.bench.check_effect_confirmation import projected_response


def step(i, action_id=1):
    ref = f"e{i}"
    return dict(step=i, event=ref, before=f"e{i-1}", group=ref, action=dict(id=action_id),
                key=[action_id, -1, -1], menu=[1, 2, 3], offered=[1, 2], ready=[1, 2],
                isolated=False, reviewed=True, reported_grants=0, readable=True,
                offers=[dict(action=dict(id=n), candidates=[n-1], ready=[n-1]) for n in (1, 2)],
                query_offers=[], query_changed=False, effects=effect_counts({}, ref),
                binding="unresolved", phase_changes=[0], contrast=dict(reference=None),
                comparison=dict(state="not_requested"), interpretation_withdrawals=0)


class CommandWindows(unittest.TestCase):
    def test_no_recredit_when_a_scope_crosses_the_observation_limit(self):
        rows = [step(n) for n in range(1, 302)]
        for r in rows:
            r.update(scopes=[], opportunities=[], revoked=[])
        rows[299]["reported_grants"] = 1
        rows[299]["scopes"].append(dict(action=dict(id=1), controlled=False, issued="grant", status="supported",
                                         outside=False))
        rows[300]["opportunities"].append(dict(action=dict(id=1), grant_event="e300", confirmed=True,
                                               ready=True, eligible=True))
        result = dimension_ranges(rows)
        first, later = result["first_300"], result["later"]
        self.assertEqual((first["actions"], later["actions"]), (300, 1))
        self.assertEqual((first["domains"]["1"]["grants"], later["domains"]["1"]["grants"]), (1, 0))
        self.assertEqual((first["domains"]["1"]["confirmed_reencounters"],
                          later["domains"]["1"]["confirmed_reencounters"]), (0, 1))
        self.assertEqual(len(first["domains"]), 7)
        self.assertIsNone(dimension_ranges(rows[:300])["later"])

    def test_unsettled_commands_and_mixed_manifests_cannot_close_dimension_layers(self):
        report = dict(audited_head=dict(manifest="m"), independent_audit=dict(ordinary=1),
                      supervision=dict(implementation_commit="src", solver_source_sha256="hash"),
                      confirmed_resets=[{}], confirmed_ordinary=2)
        audit = dict(isolated_dispatches={})
        self.assertEqual(dimension_windows(None, "g", report, audit, {})["status"], "pending_review")
        report["confirmed_ordinary"] = 1
        self.assertEqual(dimension_windows(None, "g", report, dict(isolated_dispatches={"r": {}}),
                                           {})["status"], "incomplete_dispatch_contracts")
        coverage = dict(game="g", build="src", independent_model_complete=True,
                        resets=1, origin=dict(manifest="m"), ordinary=1)
        recorded = dict(commit="src", build="hash", resets=1, cognitive_manifest="swapped", trace=[{}])
        with patch("scripts.v19_action_coverage.action_coverage", return_value=coverage), \
                patch("scripts.v21_click_readers.audit_capture", return_value=recorded), \
                self.assertRaisesRegex(ValueError, "single verified snapshot"):
            dimension_windows(None, "g", report, audit, {})

    def test_menu_and_exact_proposals_do_not_multiply_by_question_count(self):
        click = dict(id=6, x=0, y=1)
        other = dict(id=6, x=1, y=0)
        p = dict(action=click, source="experiment", ready=True)
        decision = dict(task_arbitration=dict(candidates=[p, dict(p, source="history"),
                                                           dict(p, action=other, ready=False)]),
                        query_batch=dict(proposals=[], changed=True, without=dict(action=other)))
        row = dict(action=click, menu=[1, 6], offered=[6], offered6=[[0, 1], [1, 0]],
                   ready=[6], ready6=[[0, 1]], proposals=0)
        index = candidate_index(decision, row)
        self.assertEqual([p["candidates"] for p in index["offers"]], [[0, 1], [2]])
        self.assertTrue(index["query_changed"])
        self.assertEqual(index["query_baseline"], other)
        for bad in (dict(ready6=[[1, 0]]), dict(action=other), dict(offered6=[[0, 1]])):
            with self.assertRaises(ValueError):
                candidate_index(decision, dict(row, **bad))
        decision["query_batch"]["changed"] = False
        with self.assertRaises(ValueError):
            candidate_index(decision, row)

    def test_zero_is_readable_even_when_applicability_remains_unknown(self):
        read = dict(event="e", status="supported", actual=0, observable=True, independent=True,
                    observation_reason="observed", window="final")
        ports = [read, dict(read, status="unknown"), dict(read, actual=None, observable=False,
                                                          status="unknown", observation_reason="boundary")]
        result = effect_counts(dict(effect_query_checks=ports), "e")
        self.assertEqual(result["state"], "partial")
        self.assertEqual(result["counts"], dict(ports=3, read=2, unread=1, numeric_zero=2,
                                                individually_read_supported=1))
        self.assertEqual(result["statuses"]["unknown"], 2)
        self.assertEqual(result["read_outcomes"], {"supported": 1, "unknown": 1})
        self.assertEqual(result["unread_outcomes"], {"unknown": 1})
        self.assertEqual(effect_counts({}, "e")["state"], "unknown")
        self.assertEqual(effect_counts(dict(effect_query_checks=[]), "e")["state"], "no_query")
        for change in (dict(event="foreign"), dict(observable=False), dict(actual=None)):
            with self.assertRaises(ValueError):
                effect_counts(dict(effect_query_checks=[dict(read, **change)]), "e")

    def test_comparison_is_frozen_and_group_membership_is_not_independence(self):
        def frame(pixel):
            return dict(frame=[[[pixel]]], state="NOT_FINISHED", levels_completed=0, game_id="a", guid="b")
        raw = dict(e0=frame(0), e1=frame(1), e2=frame(2))
        expected = projected_response(raw["e0"], raw["e1"], "ordered")
        source = dict(step(1), published_window="ordered", boundary="continuous")
        row = dict(step(2), group="e1", boundary="continuous")
        trial = dict(seed="e1", action=row["action"], source_action=source["action"], stage="repeat",
                     reads=["e0", "e1"], expected=dict(window="ordered", ordered=expected))
        feedback = dict(event="e2", stage="repeat", status="pending", verdict="different")
        def read(record=row, original=source, actual=feedback):
            return comparison(record, trial, actual, {"e1": original}, raw.__getitem__)
        self.assertEqual(read()["state"], "comparable")
        self.assertIs(read()["different_groups"], False)
        with self.assertRaises(ValueError):
            read(original=dict(source, published_window="indexed"))
        with self.assertRaises(ValueError):
            read(record=dict(row, group="e2"))
        with self.assertRaises(ValueError):
            read(actual=dict(feedback, verdict="same_at_origin"))
        raw["e2"]["levels_completed"] = 1
        crossing = dict(row, boundary="level_boundary")
        self.assertEqual(read(crossing, actual=dict(event="e2", status="scene_boundary"))["state"], "unread")
        with self.assertRaises(ValueError):
            read(crossing)
        self.assertEqual(projected_verdict(expected, dict(pattern=None), "final", "repeat", None), "unresolved")

    def test_revisit_without_payment_and_shared_loss_follow_the_issued_command(self):
        rows = [step(i, 2 if i in (6, 8) else 1) for i in range(1, 9)]
        rows[4]["reported_grants"] = 1
        rows[6].update(control_adoptions=1, independent_support=1)
        grant = dict(issued="g", grant=None, status="supported", verified=True, controlled=False,
                     outside=True, conflict=False, selected=True, owner="spatial", group="e5",
                     question="q", scope="x", action=dict(id=1), before="e4", withdrawn=None, ports={})
        use = dict(grant, issued=None, grant="g", grant_event="e5", group="e7", before="e6", controlled=True)
        opportunity = dict(scope="x", action=dict(id=1), owner="spatial", grant="g", questions=["q", "alias"],
                           ready=True, eligible=True, eligible_questions=["q"], selected=False)
        def evidence(event, uses, offers=(), retirements=()):
            return dict(event=event, control_evidence=dict(roles=[], controls=uses, withdrawals=[],
                                                          opportunities=offers, object_retirements=retirements))
        controls = control_report([
            evidence("e5", [grant]), evidence("e6", [], [opportunity]),
            evidence("e7", [use], [dict(opportunity, selected=True)]),
            evidence("e8", [], retirements=[dict(grant="g", scope="x", lost=["reader"])]),
        ])
        link_controls(rows, controls)
        ranges = [dict(start=1, end=5), dict(start=6, end=8)]
        full, windows = split_windows(rows, ranges, controls)
        self.assertEqual([w["tail"] for w in windows], [False, True])
        first, tail = (w["domains"]["1"] for w in windows)
        self.assertEqual((first["grants"], first["selected_adoptions"]), (1, 0))
        self.assertEqual((tail["grants"], tail["active_reencounters"], tail["confirmed_reencounters"]), (0, 2, 1))
        self.assertEqual((tail["selected_adoptions"], tail["independently_supported"], tail["withdrawals"]), (1, 1, 1))
        self.assertEqual(full["2"]["withdrawals"], 0)
        self.assertEqual(rows[-1]["revoked"][0]["grant_event"], "e5")
        self.assertEqual(full["3"]["status"], "available_untried")
        self.assertEqual(full["4"]["status"], "no_public_opportunity")
        for corrupt in (rows[1:], rows + [rows[-1]]):
            with self.assertRaises(ValueError):
                split_windows(corrupt, ranges, controls)
        with self.assertRaises(ValueError):
            split_windows(rows, ranges, dict(controls, grants=2))
        with self.assertRaises(ValueError):
            link_controls([*rows[:6], dict(rows[6], action=dict(id=2)), rows[-1]], controls)

    def test_build_budget_and_request_identity_are_mandatory(self):
        base = dict(game="a", origin=dict(commit="v1", source_sha256="h", agent_template="t",
                                          diagnostic_overrides={}, earlier_charges=0), launch_build="native",
                    budget=5, ordinary=5, resets=[], windows=[dict(tail=False)])
        for altered in (dict(game="a"), dict(launch_build="other"), dict(budget=12),
                        dict(origin=dict(base["origin"], commit="v2"))):
            with self.assertRaises(ValueError):
                batch([base, dict(dict(base, game="b"), **altered)], ["a", "b"])


@unittest.skipUnless(os.environ.get("TDDE_COMMAND_REPORTS"), "Optional verified command reports")
class OriginalWindows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(os.environ["TDDE_COMMAND_REPORTS"])
        cls.short, cls.pair = (json.loads((root / f"ledger-{name}.json").read_bytes()) for name in ("short", "pair"))

    def test_distinct_builds_and_grouped_counts(self):
        self.assertEqual(self.short["commit"][:8], "4d498f43")
        self.assertEqual(self.pair["commit"][:8], "0c2f1a31")
        self.assertEqual((len(self.short["sessions"]), self.short["ordinary"], self.short["windows"]), (25, 125, 25))
        self.assertEqual((self.pair["ordinary"], self.pair["windows"], self.pair["tails"]), (24, 6, 2))
        for data in (self.short, self.pair):
            for session in data["sessions"]:
                rows = session["trace"]
                self.assertEqual(session["domains"], layers(rows))
                self.assertEqual([ref for w in session["windows"] for ref in w["events"]], [r["event"] for r in rows])
                for w in session["windows"]:
                    self.assertEqual(w["domains"], layers(rows[w["first"] - 1:w["last"]]))

    def test_short_public_denominators(self):
        def totals(key):
            return [sum(s["domains"][str(i)][key] for s in self.short["sessions"]) for i in range(1, 8)]
        self.assertEqual(totals("menus"), [80, 80, 85, 85, 45, 95, 30])
        self.assertEqual(totals("paid"), [23, 17, 17, 16, 7, 44, 1])
        self.assertEqual(totals("proposed_commands"), [80, 74, 73, 67, 33, 3886, 30])
        self.assertEqual(sum(totals("query_proposals")), 31)
        ports = Counter()
        for s in self.short["sessions"]:
            for r in s["trace"]:
                ports.update(r["effects"]["counts"])
                if r["action"]["id"] == 7:
                    self.assertEqual(r["isolation"]["status"], "verified")
        self.assertEqual((ports["ports"], ports["read"], ports["unread"]), (862, 552, 310))
        domains = [s["domains"]["1"] for s in self.short["sessions"]]
        for field, count in (("read_outcomes", 102), ("unread_outcomes", 306)):
            self.assertEqual(sum(d[field].get("unknown", 0) for d in domains), count)

    def test_scope_support_cannot_be_upgraded_to_outside_evidence(self):
        lp, ls = self.pair["sessions"]
        self.assertEqual(lp["trace"][7]["comparison"]["state"], "unread")
        self.assertEqual(lp["trace"][7]["boundary"], "level_boundary")
        self.assertEqual(lp["domains"]["6"]["comparable"], 3)
        rows = [c for r in ls["trace"] for c in r["scopes"]]
        self.assertEqual([c["status"] for c in rows], ["supported"]*5)
        self.assertEqual(len({c["group"] for c in rows}), 1)
        self.assertTrue(all(c["verified"] and not c["outside"] for c in rows))
        self.assertEqual(ls["control"]["grants"], 0)


if __name__ == "__main__":
    unittest.main()
