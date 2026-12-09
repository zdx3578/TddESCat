import unittest

from scripts.v14_public_diagnosis_audit import window_residual_comparison
from scripts.v14_public_prefix import window_public_observation
from scripts.v14_public_windows import group_action_windows


def snapshot(count, *, terminal=False, late=False):
    reset = dict(event="reset", command="c000000002", sequence=2,
                 public=dict(after=dict(state="NOT_FINISHED", available_actions=[1])))
    rows = []
    metadata = dict(watermarks={}, verdicts={}, fits={})
    for step in range(1, count+1):
        ref = f"event-{step}"
        before = rows[-1]["event"] if rows else reset["event"]
        after = dict(state="WIN" if terminal and step == count else "NOT_FINISHED", available_actions=[1])
        evidence = dict(action=dict(id=1), public=dict(before=dict(available_actions=[1]), after=after,
                                                      phases=[dict(changed=1, returned_by_final=0)]))
        rows.append(dict(event=ref, sequence=step+2, command=f"c{step+2:09}", before=before,
                         response=f"blob-{step}", source="committed_verdict", verdict="L", evidence=evidence))
        metadata["watermarks"][ref] = dict(cognition=dict(open={}))
        metadata["verdicts"][ref] = dict(event=ref, sequence=step+2)
    if late:
        metadata["watermarks"]["event-5"]["cognition"]["open"]["event-5"] = dict(status="O")
        metadata["verdicts"]["event-5"] = dict(event="event-6", sequence=8)
    return dict(confirmed_actions=rows, confirmed_resets=[reset], unconfirmed_commands=[], window_evidence=metadata)


class ActionWindowTests(unittest.TestCase):
    def test_failure_at_exact_boundary_stays_with_last_confirmed_step(self):
        data = snapshot(5)
        data["unconfirmed_commands"].append(dict(command="c000000008", completion="prepared"))
        report = group_action_windows(data, None, {"state": "FAILED"})
        window, = report["windows"]
        self.assertTrue(window["complete"])
        self.assertEqual(window["end"], 5)
        self.assertEqual(window["claims"]["next_dispatch"]["color"], "red")
        self.assertEqual(window["earliest_failure"]["event"], "event-5")
        self.assertEqual(window["termination"]["unconfirmed"], data["unconfirmed_commands"])

    def test_terminal_tail_needs_no_successor(self):
        report = group_action_windows(snapshot(3, terminal=True), None, {"state": "FINISHED"})
        window, = report["windows"]
        self.assertFalse(window["complete"])
        self.assertEqual(window["end"], 3)
        self.assertEqual(window["termination"]["state"], "public_terminal")
        self.assertEqual(window["claims"]["next_dispatch"]["color"], "gray")
        self.assertEqual(window["termination"]["terminal_proof"],
                         {"kind": "original_terminal_receipt", "event": "event-3"})

    def test_missing_diagnosis_rows_do_not_change_the_opportunity_count(self):
        raw = dict(indexed_residuals=dict(status="readable", ids=["phase-1"]))
        action = dict(event="fifth", receipt=dict(public=raw), audit=None)
        for rows in ({}, {"fifth": {"residuals": None}}, {"fifth": {"residuals": []}}):
            with self.subTest(rows=rows):
                result = window_residual_comparison(rows, [action], {"fifth"}, indexed_contract=True)
                self.assertEqual(result["eligible_residuals"], 1)
                self.assertEqual(result["missed_residuals"], [("fifth", "phase-1")])

    def test_unavailable_or_unadjudicated_source_remains_pending(self):
        action = dict(event="fifth", receipt=dict(public=dict(
            indexed_residuals=dict(status="readable", ids=["phase-1"]))), audit=None)
        early = window_residual_comparison({}, [action], set(), indexed_contract=True)
        self.assertEqual(early["eligible_residuals"], 0)
        self.assertEqual(early["unresolved_residuals"], [dict(
            event="fifth", reason="awaiting_adjudication", indexed_ids=["phase-1"])])
        action["receipt"]["public"].clear()
        later = window_residual_comparison({}, [action], {"fifth"}, indexed_contract=True)
        self.assertEqual(later["missed_residuals"], [])
        self.assertEqual(later["unresolved_residuals"][0]["reason"], "raw_phase_unavailable")

    def test_later_adjudication_does_not_rewrite_the_earlier_window(self):
        first, second = group_action_windows(snapshot(6, late=True), None, {"state": "RUNNING"})["windows"]
        self.assertEqual(first["actions"][-1]["cognition"]["verdict"], "O")
        self.assertEqual(first["later_adjudications"], [])
        change, = second["later_adjudications"]
        self.assertEqual((change["source_step"], change["event"], change["effective_verdict"]), (5, "event-6", "L"))
        self.assertEqual(second["cumulative"]["ordinary_steps"], 6)

    def test_transient_restored_pixels_remain_visible_in_order(self):
        original = [[0, 0], [1, 1]]
        middle = [[0, 2], [1, 3]]
        final = [[0, 0], [1, 3]]
        prior = dict(state="NOT_FINISHED", levels_completed=0, frame=[original])
        observation = window_public_observation(
            {"action": {"id": 1}, "frame_shapes": [[2, 2], [2, 2]]},
            dict(prior, frame=[middle, final]), prior)
        self.assertEqual([row["changed"] for row in observation["phases"]], [2, 1])
        self.assertEqual([row["returned_by_final"] for row in observation["phases"]], [1, 0])


if __name__ == "__main__":
    unittest.main()
