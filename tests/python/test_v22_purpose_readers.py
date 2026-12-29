"""Retiring one training label must not concatenate two different times."""
import unittest

import numpy as np

from scripts.v22_generated_routes import use_key
from tests.bench.v22_handoff_arms import sample
from tests.bench.v22_purpose_readers import Censored, group_of, alignment, reading, scan, coverage


def command(i):
    return [i, -1, -1]


def response(colour):
    return dict(frame=[[[colour, 3]]], state="NOT_FINISHED", full_reset=False, levels_completed=0,
                available_actions=[1, 2, 3, 4])


def chain():
    return [sample(response(k), response(k+1), command(k), str(k), str(k-1)) for k in [1, 2, 3]]


def basis():
    e = dict(id="object", prior=2, members=[[0, 0]], guards=[], phase=0, value=5)
    return dict(effect=e, command=command(2), key=use_key(command(2), e), event="2", group="2")


class CensoredHistories(unittest.TestCase):
    def test_lag_still_means_one_physical_transition(self):
        history = chain()
        view = Censored(history, np.array([[4, 3]]), command(4), {"2"})
        self.assertEqual([t.event for t in view.samples], ["1", "3"])
        self.assertEqual(view.column((1, 1)), [-1, 2, 3])
        self.assertEqual(view.column((1, -1)), [-1, 3, 4])
        self.assertEqual(view.value(2, (2, 1)), 2)
        self.assertEqual(view.value(2, (0, 1)), 4)
        self.assertEqual(list(view.groups())[0][1], [258, 772])
        with self.assertRaises(ValueError):
            Censored(history, np.array([[4, 3]]), command(4), {"future"})

    def test_no_exposed_label_and_same_command(self):
        history = chain()[:1]
        view = Censored(history, np.array([[2, 3]]), command(1), {"1"})
        self.assertEqual(view.samples, ())
        self.assertEqual(view.column((1, 1)), [1])
        self.assertEqual(list(view.groups()), [])
        self.assertEqual(view.with_command(command(3)).value(0, (0, 1)), 2)

    def test_same_confirmation_requires_distinct_independent_payment(self):
        self.assertEqual(group_of("A", "B"), "distinct")
        self.assertEqual(group_of("A", "A"), "shared")
        self.assertEqual(group_of(None, "A"), "unknown")
        self.assertEqual(group_of(None, None), "unknown")

    def test_role_requires_members_guard_and_command(self):
        source = basis()
        e = source["effect"]
        frame = np.array([[2, 3]])
        self.assertEqual(alignment(source, command(2), frame, {"o": e}), "same")
        self.assertEqual(alignment(source, command(3), frame, {"o": e}), "other_command")
        self.assertEqual(alignment(source, command(2), np.array([[5, 3]]), {}), "missing_input")
        self.assertEqual(alignment(source, command(2), frame, {}), "no_projection")
        self.assertEqual(alignment(source, command(2), frame, {"o": dict(e, guards=[[1, 0, 3]])}), "other_guard")
        self.assertEqual(alignment(source, command(2), frame, {"o": dict(e, members=[[0, 0], [1, 0]])}), "regrouped")

    def test_censoring_one_joint_training_example_can_improve_or_hurt(self):
        sample0 = sample(response(2), response(5), command(2), "2", "1")
        current = response(2)
        merit = reading(basis(), [sample0], current, command(2), response(5), {"2": "2"})
        self.assertEqual(merit["status"], "same")
        self.assertEqual(merit["single"]["loss"]["goal"]["avoided"], 1)
        self.assertEqual(merit["single"]["status"], "no_projection")
        adverse = reading(basis(), [sample0], current, command(2), response(2), {"2": None})
        self.assertEqual(adverse["single"]["loss"]["all"]["avoided"], -1)
        self.assertIsNone(adverse["confirmation"])
        with self.assertRaises(ValueError):
            reading(basis(), [sample0], current, command(2), response(2), {"2": "2"}, expected={})

    def test_same_command_is_not_a_new_use_when_role_or_segment_changed(self):
        source = basis()
        payment = dict(command=command(2), keys=[], reads=["1", "2"], event="3", segment=1, boundary="continuous")
        later = dict(payment, event="4", keys=[source["key"]])
        markers = scan(source, [payment, later], 1)
        self.assertEqual(markers["first"], "3")
        self.assertEqual(markers["same_command"], "3")
        self.assertEqual(markers["same_role"], "4")
        boundary = scan(source, [payment, dict(later, segment=2)], 1)
        self.assertIsNone(boundary["same_role"])
        self.assertEqual(boundary["status"], "boundary")
        changed = scan(source, [payment, dict(later, reads=["3"])], 1)
        self.assertEqual(changed["status"], "withdrawn")
        self.assertEqual(scan(source, [], 1)["status"], "pending")


    def test_silent_fallback_does_not_become_an_explicit_prediction(self):
        image = np.array([[2, 3, 4, 5]], dtype=np.uint8)
        a, b = dict(members=[[0, 0], [1, 0]], phase=0), dict(members=[[1, 0], [2, 0]], phase=0)
        old = np.array([[6, 8, 4, 5]], dtype=np.uint8)
        new = np.array([[2, 9, 7, 5]], dtype=np.uint8)
        expected = np.array([[2, 9, 4, 5]], dtype=np.uint8)
        domains = coverage(expected, old, new, [a], [b], [[0, 0, 2], [1, 0, 3]])
        self.assertEqual(set(domains), {"both", "new_only", "lost", "neither"})
        self.assertEqual(domains["both"]["goal"]["fixed"], 1)
        self.assertEqual(domains["lost"]["goal"]["fixed"], 1)
        self.assertEqual(domains["new_only"]["all"]["added"], 1)
        self.assertEqual(domains["neither"]["all"]["sites"], 1)
        with self.assertRaises(ValueError):
            coverage(image, old, new, [a, a], [b], [[0, 0, 2]])

    def test_duplicate_and_other_current_command(self):
        from scripts.v22_generated_reads import encoded
        history = chain()
        view = Censored(history, np.array([[4, 3]]), command(4), {"2"})
        self.assertEqual(view.with_command(command(1)).value(2, (0, 0)), encoded(command(1)))
        self.assertEqual(view.with_command(command(3)).column((0, 0))[-1], encoded(command(3)))
        with self.assertRaises(ValueError):
            Censored(history + [history[-1]], np.array([[4, 3]]), command(4), {"2"})


    def test_first_typed_use_does_not_reopen_a_closed_trial(self):
        src = basis()
        changed = dict(src["effect"], guards=[[1, 0, 3]])
        exposure = dict(event="3", segment=1, boundary="continuous", reads=["1", "2"],
                        command=src["command"], keys=[use_key(src["command"], changed)],
                        expected={"e": changed})
        later = dict(exposure, event="4", keys=[src["key"]], expected={"e": src["effect"]})
        r = scan(src, [exposure, later], 1)
        self.assertEqual(r["same_members"], "3")
        self.assertEqual(r["same_role"], "4")
        self.assertEqual(r["status"], "reused")
        for unrelated in (dict(changed, prior=3), dict(changed, members=[[1, 0]]), dict(changed, phase=1)):
            other = dict(exposure, expected={"e": unrelated}, keys=[use_key(src["command"], unrelated)])
            self.assertIsNone(scan(src, [other], 1)["same_members"])
        self.assertIsNone(scan(src, [dict(exposure, keys=[])], 1)["same_members"])
        self.assertIsNone(scan(src, [dict(exposure, command=command(3))], 1)["same_members"])
        self.assertIsNone(scan(src, [dict(exposure, segment=2)], 1)["same_members"])
        self.assertEqual(scan(src, [dict(exposure, available=[1, 3]), later], 1)["status"], "unavailable")


    def test_switching_the_admitted_anchor_closes_a_still_visible_example(self):
        source = dict(basis(), anchor="old")
        paid = dict(event="3", segment=1, boundary="continuous", reads=["1", "2"], anchor="new",
                    command=source["command"], keys=[source["key"]])
        r = scan(source, [paid], 1)
        self.assertEqual(r["status"], "withdrawn")
        self.assertIsNone(r["same_role"])
        self.assertIsNone(r["first"])


if __name__ == "__main__":
    unittest.main()
