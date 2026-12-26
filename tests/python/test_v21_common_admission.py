from copy import deepcopy
import unittest

from scripts.v21_operator_monitor import check_common_admission, reset_primitive_schedule, verify_primitive_menu
from tests.bench.v21_admission_review import inspect_admission, tally
from tests.python.test_v21_timing_probes import dispatch, prefix


def offer(aid=1, *, supplied=True):
    monitored = dispatch()[1]["task_arbitration"]["choice"]
    probe = dict(before="s5", command=[aid, -1, -1], supplied=supplied, id="test")
    control = dict(status="offered", command=probe["command"], probe=probe, before="s5", id="test")
    proposal = dict(source="intervention", reason="sample_action_alternative", action=dict(id=aid),
                    common_probe=probe, control=False)
    if supplied:
        candidates = [monitored, proposal]
    else:
        candidates = [dict(monitored, common_probe=probe)]
    return dict(primitive_menu=dict(version=2, ordinal=4, menu=[1, 2, 3], scheduled=[1, 2, 3], presented=[2]),
                task_arbitration=dict(candidates=candidates, service_index=4),
                adjacent_effect=dict(version=5, before="s5", control=control))


class CommonAdmissionTests(unittest.TestCase):
    def test_prior_failure_and_level_boundary_release_old_debt_but_same_level_retry_does_not(self):
        public = dict(state="NOT_FINISHED", levels_completed=0, available_actions=[1, 2, 3])
        decision = offer()
        decision["adjacent_effect"]["control"]["admission"] = dict(
            ordinal=4, level=0, eligible=[1, 2, 3], deferred=[])
        due = {(0, 1): (0, 6)}
        reset_primitive_schedule(due, public, dict(public))
        self.assertEqual(due, {(0, 1): (0, 6)})
        with self.assertRaisesRegex(ValueError, "primitive admission"):
            check_common_admission(decision, public, due)
        for previous in (None, dict(public, state="GAME_OVER"), dict(public, levels_completed=1)):
            deadlines = dict(due)
            reset_primitive_schedule(deadlines, previous, public)
            self.assertEqual(deadlines, {})
            check_common_admission(decision, public, deadlines)

    def setUp(self):
        self.prior = dict(levels_completed=0, available_actions=[1, 2, 3])

    def verify(self, decision, deadlines=None):
        verify_primitive_menu(decision, self.prior, prefix(), deadlines or {}, 4, timing={})

    def test_receipt_only_updates_the_next_cutoff(self):
        dec = offer()
        dec["adjacent_effect"]["control"] = dict(status="no_question",
            admission=dict(level=0, ordinal=4, eligible=[1, 2, 3], deferred=[]))
        event = dict(event_id="e5", before_ref="s5", sequence=5,
                     action=dict(id=2), dispatch=dict(decision_sha256="d"))
        feedback = dict(intervention_feedback=dict(schedule=dict(repeats=1, eligible_at=12)))
        deadlines = {}
        row = inspect_admission(event, self.prior, dec, feedback, deadlines)
        self.assertEqual(deadlines, {(0, 2): (1, 12)})
        self.assertEqual(tally([row]), dict(actions=1, ordinary=1, scheduled_updates=1))
        with self.assertRaisesRegex(ValueError, "cutoff"):
            inspect_admission(event, self.prior, dec, feedback, deadlines)

    def test_rejected_premature_proposal_does_not_count_as_execution(self):
        row = dict(command=[1, -1, -1], proposal=[2, -1, -1], supplied=True,
                   adopted=False, matched=False, changed=False, released=False, premature=True)
        totals = tally([row, dict(row, adopted=True, matched=True, changed=True, command=row["proposal"])])
        self.assertEqual(totals["premature"], 2)
        self.assertEqual(totals["premature_changed_adopted"], 1)

    def test_new_proposal_or_shared_measurement(self):
        self.verify(offer())
        self.verify(offer(2, supplied=False))

    def test_new_proposal_cannot_hide_a_missing_timing_witness(self):
        dec = offer()
        dec["task_arbitration"]["candidates"].pop(0)
        with self.assertRaises(ValueError):
            self.verify(dec)
        with self.assertRaises(ValueError):
            self.verify(offer(2))

    def test_unbound_proposal_and_extra_votes(self):
        for key, value in (("command", [3, -1, -1]), ("before", "s4"), ("id", "other"), ("supplied", 1)):
            dec = offer()
            p = dec["task_arbitration"]["candidates"][-1]
            p["common_probe"] = dict(p["common_probe"], **{key: value})
            with self.assertRaises(ValueError):
                self.verify(dec)
        dec = offer()
        candidates = dec["task_arbitration"]["candidates"]
        candidates.append(deepcopy(candidates[-1]))
        with self.assertRaises(ValueError):
            self.verify(dec)

    def test_added_proposal_cannot_release_a_delayed_primitive(self):
        dec = offer()
        dec["primitive_menu"]["scheduled"] = [2, 3]
        with self.assertRaisesRegex(ValueError, "Unscheduled"):
            self.verify(dec, {(0, 1): (2, 5)})

    def test_mixed_menu_keeps_clicks_and_filters_worker_alternatives(self):
        self.prior["available_actions"].extend([6, 7])
        dec = offer()
        del dec["primitive_menu"]
        ctrl = dec["adjacent_effect"]["control"]
        ctrl["admission"] = dict(level=0, ordinal=4, eligible=[1, 2],
                                 deferred=[dict(id=3, repeats=0, due=5, released=False)])
        inputs = dict(actions=[[1, -1, -1], [6, 5, 5]])
        ctrl["backend"] = dict(input=inputs)
        deadlines = {(0, 3): (0, 5)}
        check_common_admission(dec, self.prior, deadlines)
        with self.assertRaisesRegex(ValueError, "cutoff"):
            check_common_admission(dec, self.prior, {})
        inputs["proof"] = dict(bindings=[[1, -1, -1], [3, -1, -1]], paths=[[1]])
        with self.assertRaisesRegex(ValueError, "Deferred"):
            check_common_admission(dec, self.prior, deadlines)
        ctrl["purpose"] = "continue"
        check_common_admission(dec, self.prior, deadlines)
        inputs["proof"]["paths"] = [[1, 2]]
        with self.assertRaisesRegex(ValueError, "Deferred"):
            check_common_admission(dec, self.prior, deadlines)
        inputs["proof"] = None
        inputs["actions"].append([7, -1, -1])
        with self.assertRaisesRegex(ValueError, "Deferred"):
            check_common_admission(dec, self.prior, deadlines)

    def test_pure_clicks_have_no_inferred_primitive_release(self):
        dec = offer()
        del dec["primitive_menu"]
        self.prior["available_actions"] = [6]
        ctrl = dec["adjacent_effect"]["control"]
        ctrl.update(admission=dict(level=0, ordinal=4, eligible=[], deferred=[]), command=[6, 2, 1])
        check_common_admission(dec, self.prior, {(0, 1): (1, 12)})
        ctrl["admission"]["eligible"] = [1]
        with self.assertRaises(ValueError):
            check_common_admission(dec, self.prior, {})
