"""Cross-check scarce, skipped and unissued opportunities against the same frozen frames."""
from copy import deepcopy
import gzip
from hashlib import sha256
import json
from unittest import TestCase

import numpy as np

from scripts import v22_step_recheck as verify
from scripts.v22_step_sources import domain, plan_reading, verify_settlement


class OpportunityTests(TestCase):
    def observation(self, step, *, cmd=None, menu=None, before=None, actual=None, writes=(), hold=False,
                    ordered=(), opportunities=None, boundary="continuous"):
        before = [[0, 1], [2, 3]] if before is None else before
        return verify.command_reading(step, 1, [1, -1, -1] if cmd is None else cmd,
                                      verify.frame(before), [before] if actual is None else actual,
                                      [1, 6, 7] if menu is None else menu, boundary, writes, hold,
                                      ordered=ordered, extent=len(ordered) if ordered else None,
                                      opportunities=opportunities)

    def test_all_categories_and_zero_denominator(self):
        stats = verify.population(list(verify.STATES))
        self.assertEqual(stats["eligible"], 7)
        self.assertAlmostEqual(stats["coverage"]["rate"], 2/7)
        self.assertAlmostEqual(stats["conditional"]["rate"], 1/2)
        self.assertAlmostEqual(stats["fulfilled_share"]["rate"], 1/7)
        for states in ([], ["no_opportunity"], ["not_due"]):
            self.assertIsNone(verify.population(states)["fulfilled_share"]["rate"])
        for bad in (["healthy"], {"fulfilled": -1}, {"fulfilled": True}):
            with self.assertRaises(ValueError):
                verify.population(bad)
        self.assertEqual(verify.conjunct(["missing_read", "violated"]), "violated")
        self.assertEqual(verify.conjunct(["fulfilled", "unknown"]), "unknown")
        self.assertEqual(verify.conjunct(["fulfilled", "missing_check"]), "missing_check")

    def test_explicit_hold_unknown_boundaries_and_unchosen(self):
        rows = [self.observation(1), self.observation(2, hold=True),
                self.observation(3, writes=[[0, 0, 0, 2]]),
                self.observation(4, cmd=[7, -1, -1], boundary="isolated")]
        overall = verify.aggregate(rows)
        whole, per = overall["whole"], overall["actions"]
        self.assertEqual(whole["endpoint"]["counts"]["unknown"], 1)
        self.assertEqual(whole["endpoint"]["counts"]["no_opportunity"], 1)
        self.assertAlmostEqual(whole["endpoint"]["coverage"]["rate"], 2/3)
        self.assertAlmostEqual(whole["endpoint"]["conditional"]["rate"], 1/2)
        self.assertAlmostEqual(whole["endpoint"]["fulfilled_share"]["rate"], 1/3)
        self.assertEqual(per["6"]["menu"]["legal"], 16)
        self.assertEqual(per["6"]["menu"]["reported"], 0)
        self.assertEqual(per["6"]["issued"], 0)
        self.assertIsNone(per["7"]["endpoint"]["coverage"]["rate"])

    def test_phase_failures_include_first_middle_and_last(self):
        for i in range(3):
            frames = [[[0]], [[0]], [[0]]]
            frames[i] = [[2]]
            row = self.observation(1, hold=True, before=[[0]], actual=frames, ordered=[[], [], []])
            self.assertEqual(row["ordered"], "violated")
            self.assertEqual(row["first_error"], i+1)
            self.assertEqual(row["sequence"]["site"], [0, 0, 0, 2])
            self.assertEqual(row["sequence"]["matched"], 2)
            self.assertEqual(row["endpoint"], "violated" if i == 2 else "fulfilled")
            self.assertEqual(row["restored"], int(i != 2))

    def test_recovery_is_distinct_from_a_net_return_and_early_termination(self):
        actual = [[[2]], [[0]], [[4]]]
        forecast = [[[0, 0, 0, 2]], [[0, 0, 2, 0]]]
        row = self.observation(1, before=[[0]], actual=actual, ordered=forecast)
        self.assertEqual(row["first_error"], 3)
        self.assertEqual(row["restored"], 0)
        self.assertEqual(row["sequence"]["returned"], 1)
        self.assertEqual(row["sequence"]["missing"], 1)
        extra = self.observation(1, before=[[0]], actual=actual[:1], ordered=forecast)
        self.assertEqual(extra["sequence"]["extra"], 1)
        self.assertEqual(extra["first_error"], 2)
        with self.assertRaisesRegex(ValueError, "change"):
            self.observation(1, before=[[0]], actual=actual[:1], ordered=[[], [[0, 0, 2, 1]]])

    def test_coordinate_disjoint_errors(self):
        row = self.observation(1, writes=[[0, 0, 0, 4], [1, 1, 3, 7]], actual=[[[9, 2], [2, 3]]])
        self.assertEqual(row["sites"], dict(actual=2, predicted=2, hits=0, spurious=1, omitted=1, wrong_value=1))
        for after in ([[[True]]], [[[1.5]]], [[[-1]]], [[[256]]], [[]]):
            with self.assertRaises(ValueError):
                self.observation(1, before=[[0]], actual=after)

    def test_menu_coordinate_substitution_and_incompatible_promises(self):
        cases = (dict(cmd=[6, 0, 2]), dict(cmd=[6, True, 0]), dict(cmd=[2, -1, -1]),
                 dict(cmd=[1, 0, 0]), dict(cmd=[7, -1, -1]), dict(menu=[1, 1]),
                 dict(hold=True, writes=[[0, 0, 0, 2]]), dict(writes=[[0, 0, 1, 2]]),
                 dict(writes=[[0, 0, 0, 2]]*2), dict(writes=[[0, 0, 0, 0]]))
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                self.observation(1, **case)

    def test_no_minimum_traffic_for_five_or_tail(self):
        rows = [self.observation(i, cmd=[6, 0, 1]) for i in range(1, 7)]
        for n, tails in [(0, []), (1, [True]), (4, [True]), (5, [False]), (6, [False, True])]:
            report = verify.game_reading("game", rows[:n])
            self.assertEqual([r["tail"] for r in report["windows"]], tails)
            self.assertEqual(sum(r["whole"]["issued"] for r in report["windows"]), n)
            if n:
                self.assertEqual(report["issued_clicks"]["0,1"]["issued"], n)
        with self.assertRaisesRegex(ValueError, "ordinary step"):
            verify.game_reading("game", rows[:2]+rows[3:])

    def test_ready_unselected_and_lost_actions(self):
        menu = [dict(id=1, legal=1, offered=1, ready=1, selected=1),
                dict(id=6, legal=4, offered=3, ready=1, selected=0)]
        row = self.observation(1, menu=[1, 6], opportunities=menu)
        self.assertEqual(verify.aggregate([row])["actions"]["6"]["menu"]["ready"], 1)
        for lost in (menu[:1], menu*2, [dict(menu[0], ready=0), menu[1]], [menu[0], dict(menu[1], legal=3)]):
            with self.assertRaises(ValueError):
                self.observation(1, menu=[1, 6], opportunities=lost)

    def test_paid_receipt_and_live_checks_must_match_independent_truth(self):
        reading = self.observation(1, before=[[2]], actual=[[[3]], [[2]]], hold=True,
                                   ordered=[[[0, 0, 2, 3]], [[0, 0, 3, 2]]])
        payment = dict(status="settled", covered=True, exact=True, predicted=0, changed=0, hits=0,
                       missed=0, wrong=0, counts=[1, 1], ordered=deepcopy(reading["sequence"]))
        receipt = dict(changes=[1, 1], restored=1, prediction=dict(actual=0, predicted=0, hits=0))
        counts = dict(phase_edits=2, hold_promised=1, hold_correct=1, ordered_known=1,
                      ordered_exact=1, restored=1, **{"final_"+k: v for k, v in reading["sites"].items()})
        sample = dict(counts=counts, details=dict(layers=dict(final=deepcopy(reading["sites"])),
                                              order=dict(received=2, predicted=2, first_error=None)))
        verify_settlement(reading, payment, receipt, sample)
        for change in (lambda p, r, s: p.update(covered=1),
                       lambda p, r, s: p["ordered"].update(returns=0),
                       lambda p, r, s: p["ordered"].update(first_error=2),
                       lambda p, r, s: r.update(changes=[0, 2]),
                       lambda p, r, s: r["prediction"].update(actual=1),
                       lambda p, r, s: s["counts"].update(abstained=1),
                       lambda p, r, s: s["counts"].update(ordered_known=0),
                       lambda p, r, s: s["details"]["layers"]["final"].update(hits=1)):
            damaged = deepcopy((payment, receipt, sample))
            change(*damaged)
            with self.assertRaises(ValueError):
                verify_settlement(reading, *damaged)

    def test_boundary_reconstruction_without_solver_eligibility(self):
        event = dict(action=dict(id=6, x=1, y=0))
        data = dict(game_id="g", guid="a", state="NOT_FINISHED", frame=[[[2, 1]]],
                    full_reset=False, levels_completed=2)
        self.assertEqual(domain(event, data, data), "continuous")
        for update, result in ((dict(guid="b"), "different_session"), (dict(game_id="h"), "different_game"),
                               (dict(full_reset=True), "reset"), (dict(levels_completed=3), "level_boundary"),
                               (dict(state="WIN"), "terminal"), (dict(frame=[[[2]]]), "frame_domain_changed")):
            self.assertEqual(domain(event, data, dict(data, **update)), result)
        self.assertEqual(domain(dict(action=dict(id=7)), data, data), "isolated")

    def test_complete_members_and_prefix_do_not_settle_an_early_target(self):
        cmd = [4, -1, -1]
        now = dict(step=1, command=cmd, length=2, expected=[3, 3, 1], extent=[1, 3], side="unknown",
                   members=[[[0, 0], [1, 0]]], values=[3], sites=[[0, 0], [1, 0]], positions=[1, 2],
                   question=dict(start=[1, 2], color=3, refs=[], targets=[1, 2]))
        plan = dict(status="offered", adopted=True, id="plan", step=1, issued=cmd, current=now)
        detail = dict(id="plan", step=1, length=2, missed=0, complete=True, references=True, projected=True,
                      goal=True, screen=1, covered=False, outside=1)
        sample = dict(details=dict(prefix=detail), counts=dict(plan_offered=1, plan_adopted=1, prefix_compared=1))
        before, after = np.array([[1, 2, 1]]), np.array([[3, 3, 2]])
        result = plan_reading(plan, cmd, before, after, sample)
        self.assertEqual((result["prefix"], result["screen"], result["target"]),
                         ("fulfilled", "unknown", "not_due"))
        self.assertEqual((result["inside_changes"], result["outside_changes"]), (2, 1))
        for mutation in (lambda p: p["current"]["members"][0].append([0, 0]),
                         lambda p: p["current"]["members"][0].append([-1, 0]),
                         lambda p: p["current"].update(step=2),
                         lambda p: p["current"].update(positions=[1])):
            damaged = deepcopy(plan)
            mutation(damaged)
            with self.assertRaises(ValueError):
                plan_reading(damaged, cmd, before, after, sample)


class ArchiveTests(TestCase):
    def test_record_order_predecessor_payment_and_coordinate(self):
        grid = np.zeros((64, 64), dtype=np.uint8)
        grid[0, 1] = 2
        opening = dict(levels_completed=0, state="NOT_FINISHED", action_input=dict(id=0, data={}), full_reset=True,
                       available_actions=[6], frame=[grid.tolist()])
        cmd = [6, 2, 0]
        stamp = dict(action=cmd, decision=dict(base=cmd, command=cmd, edits=[], held=True, targets=[]),
                     input=sha256(grid.tobytes()).hexdigest(), changed=False)
        reply = dict(opening, action_input=dict(id=6, data=dict(x=2, y=0)), full_reset=False)
        bodies = (dict(initial=True), opening, dict(aligned=False), stamp, reply, dict(aligned=True))
        labels = ("reset", "receipt", "settlement", "dispatch", "receipt", "settlement")
        raw = [dict(kind=kind, value=value, number=i//3, time_ns=i+1)
               for i, (kind, value) in enumerate(zip(labels, bodies, strict=True))]

        def reread(items):
            return verify.archived_steps(gzip.compress("\n".join(map(json.dumps, items)).encode()))

        self.assertEqual(reread(raw)[0]["endpoint"], "fulfilled")
        for change in (lambda z: z[0].update(number=1), lambda z: z[2].update(kind="receipt"),
                       lambda z: z[3]["value"].update(input=sha256(grid.T.tobytes()).hexdigest()),
                       lambda z: z[4]["value"]["action_input"]["data"].update(x=3),
                       lambda z: z[5]["value"].update(aligned=False), lambda z: z[4].update(time_ns=2),
                       lambda z: z.pop()):
            damaged = deepcopy(raw)
            change(damaged)
            with self.assertRaises(ValueError):
                reread(damaged)
