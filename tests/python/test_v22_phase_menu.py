"""Only the menu and verified prior commands can open a non-coordinate question."""
from copy import deepcopy
from io import BytesIO
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from scripts.v22_generated_reads import Prefix
from scripts.v22_operational import digest
from scripts.v22_phase_menu import select, SelectionTotals
from scripts.v22_phase_questions import verify_cut
from scripts.v22_phase_trials import Log, collect, event_key, paid
from tests.python.test_v22_projection_receipts import fixture, sample


class TestPhaseMenu(TestCase):
    def test_coverage_before_repeating_a_transition(self):
        samples = []
        for i, a in enumerate((1, 2, 1, 1, 2, 2), 1):
            q = select(f"e{i-1}", samples, [2, 7, 1, 6])
            self.assertEqual(q["command"], [a, -1, -1])
            self.assertEqual(q["before"], f"e{i-1}")
            self.assertFalse(q["control"])
            samples.append(SimpleNamespace(event=f"e{i}", command=q["command"]))
        self.assertIsNone(select("e6", samples, [6, 7]))
        self.assertRaises(ValueError, select, "e5", samples, [1, 2])
        self.assertEqual(select("e6", samples, [1, 5])["command"], [5, -1, -1])

    def test_separate_unavailable_missing_and_unrequested(self):
        total = SelectionTotals()
        total.record(1, None)
        result = dict(counts=dict(announced=6, comparable=3, unavailable=1, boundary=2),
                      cells=dict(candidate=dict(right_right=1, wrong_right=1, right_wrong=1,
                                               unknown=1, boundary=2),
                                 raw=dict(right_missing=1, wrong_right=1, right_wrong=1,
                                          unknown=1, boundary=2)))
        total.record(2, result)
        report = total.finish()
        self.assertEqual(report["no_phase"], 1)
        self.assertEqual(report["with_phase"], 1)
        self.assertEqual(report["missing_on_comparable"], 1)
        self.assertEqual(report["counts"]["unavailable"], 1)
        self.assertEqual(report["counts"]["boundary"], 2)
        self.assertEqual(report["cells"]["candidate"]["right_wrong"], 1)
        for step in range(3, 8):
            total.record(step, None)
        self.assertEqual([(w["first"], w["last"], w["no_phase"]) for w in total.finish()["windows"]],
                         [(1, 5, 4), (6, 7, 2)])
        bad = SelectionTotals()
        self.assertRaises(ValueError, bad.record, 2, None)
        self.assertRaises(ValueError, bad.record, 1, dict(result, counts=dict(result["counts"], announced=7)))

    def test_no_mixing_historical_questions_or_click_sampler(self):
        with patch("scripts.v22_phase_trials.stimulus") as decode:
            for extra in (dict(from_reset=True), dict(questions=1), dict(prefix_ticket="historical"),
                          dict(adaptive=True), dict(recover=True), dict(balanced=True)):
                self.assertRaises(ValueError, collect, "sample", 50, None, from_menu=True, **extra)
            self.assertRaises(ValueError, collect, "sample", 0, None, from_menu=True)
            decode.assert_not_called()

    def test_no_legal_command_does_not_acquire_an_answer_or_a_charge(self):
        def review(menu, proposal=None, state="NOT_FINISHED"):
            archive = BytesIO()
            log = Log(archive, "intent", True)
            log.record(0, "issued", dict(command=[0, -1, -1], decision=None))
            reset = dict(action_input=dict(id=0, data={}), state=state, full_reset=True, levels_completed=0,
                         available_actions=menu, frame=[[[1, 1]]])
            ref = event_key(log.link, 0, reset)
            log.record(0, "reply", reset)
            log.record(0, "settled", dict(anchor=ref, native={}))
            log.record(1, "menu", dict(proposal=proposal))
            archive.seek(0)
            return paid(Log(archive, "intent", False), "sample", [], {}, None, None, menu_budget=50)

        report = review([6, 7])
        self.assertEqual(report["totals"], dict(no_command=1))
        self.assertEqual(report["menu"]["attempted"], 0)
        self.assertEqual(report["phase_projection"]["no_phase"], 0)
        self.assertEqual(review([], state="WIN")["totals"], dict(stopped_terminal=1))
        self.assertRaisesRegex(ValueError, "menu trial", review, [1])
        self.assertRaisesRegex(ValueError, "menu trial", review, [6, 7], select("wrong", [], [1]))

    def test_removing_and_resealing_the_entire_reissued_projection_is_rejected(self):
        suffix, restored = fixture()
        prefix = Prefix([sample(-1, [[1, 1]]), sample(0, [[1, 1]]), *suffix.samples],
                        suffix.current.reshape(1, 2), suffix.command)
        plan = dict(restored, region=dict(id="old"))
        self.assertEqual(verify_cut(prefix, plan, "e-1", restored), "closed")
        self.assertRaises(ValueError, verify_cut, prefix, plan, "e-1", restored, strict_projection=False)
        forged = deepcopy(restored)
        del forged["seal"], forged["phase_projection"]
        forged["seal"] = digest(forged)
        self.assertRaisesRegex(ValueError, "missing phase projection", verify_cut, prefix, plan, "e-1", forged)
        self.assertEqual(verify_cut(prefix, plan, "e-1", forged, strict_projection=False), "closed")
