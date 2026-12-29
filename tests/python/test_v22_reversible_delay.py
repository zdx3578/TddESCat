"""Eliminating a training event must not splice two separated observations."""
from unittest import TestCase
import numpy as np

from scripts.v22_generated_reads import Prefix
from tests.bench.v22_generated_prefix import raw_samples
from tests.bench.v22_reversible_delay import Restrict, variants, catalogue, collective, shape_changes, phases, matched_phases


def timeline():
    data = [([0, -1, -1], 1), ([1, -1, -1], 2), ([3, -1, -1], 2),
            ([4, -1, -1], 1), ([1, -1, -1], 2)]
    history = [dict(event=f"e{i}", action=cmd, response=dict(frame=[[[v, 3]]], levels_completed=0,
                    state="NOT_FINISHED", full_reset=False)) for i, (cmd, v) in enumerate(data)]
    return history


class Delay(TestCase):
    def test_instances_withdrawn_as_labels_still_have_distinct_predecessors(self):
        samples = raw_samples(timeline())
        full = Prefix(samples, np.array([[2, 3]]), [5, -1, -1])
        reduced = Restrict(full, {"e2", "e3"})
        self.assertEqual([s.event for s in reduced.samples], ["e1", "e4"])
        for i, j in enumerate((0, 3, 4)):
            for port in ((0, 0), (0, 1), (1, 0), (2, 2), (1, -1)):
                self.assertEqual(reduced.value(i, port), full.value(j, port))
        truncated = Prefix(reduced.samples, np.array([[2, 3]]), [5, -1, -1])
        self.assertNotEqual(reduced.value(1, (1, 0)), truncated.value(1, (1, 0)))
        self.assertEqual(reduced.ports(0, 1), full.ports(0, 3))
        with self.assertRaisesRegex(ValueError, "outside"):
            Restrict(full, {"e5"})

    def test_separate_first_second_and_joint_removals_report_the_actual_support(self):
        grid = np.array([[2, 3]])
        full = Prefix(raw_samples(timeline()), grid, [5, -1, -1])
        runs = variants(full, ["e2", "e3"])
        self.assertEqual(set(runs), {"producer", "consumer", "both"})
        for kind, (predicted, values) in runs.items():
            self.assertEqual(predicted.shape, grid.shape)
            dropped = {"producer": {"e2"}, "consumer": {"e3"}, "both": {"e2", "e3"}}[kind]
            for effect in values.values():
                self.assertTrue(dropped.isdisjoint(effect["sources"]))
        with self.assertRaisesRegex(ValueError, "adjacent"):
            variants(full, ["e1", "e3"])
        with self.assertRaisesRegex(ValueError, "adjacent"):
            variants(full, ["e3", "e2"])

    def test_same_command_as_the_previous_caller_does_not_imply_a_real_continuation(self):
        history = timeline()
        fake = dict(offer=dict(kind="prepare", scope="p", command=[1, -1, -1],
                               effect=dict(id="p", members=[[0, 0]], value=1),
                               plan=dict(wanted=[[0, 0, 2]], holds=[], caller=[3, -1, -1])),
                    served=True, changed=True, selected=[1, -1, -1])
        rows = {1: dict(route=fake, status="ready"), 2: dict(route=dict(selected=[3, -1, -1],
                    served=True, offer=dict(kind="experiment")), status=None)}
        self.assertEqual(catalogue("g", history, rows, set())["confirmed"], [])
        rows[2].update(status="executed", opened="e1")
        with self.assertRaisesRegex(ValueError, "separate"):
            catalogue("g", history, rows, set())

    def test_withdrawing_all_producers_keeps_the_observed_image_and_can_change_a_prediction(self):
        grid = np.array([[1, 3]], dtype=np.uint8)
        full = Prefix(raw_samples(timeline()[:3]), grid, [1, -1, -1])
        from tests.bench.v22_reversible_delay import forecast
        expected, table = forecast(full)
        self.assertEqual(expected.tolist(), [[2, 3]])
        record = dict(events=["e1", "e2"], induced=["e1"], key="pair")
        cohort = collective(full, [record], expected, table, [[2, 3]])
        self.assertEqual(cohort["joint"]["all"]["avoided"], 1)
        self.assertEqual(cohort["joint"]["all"]["changed"], 1)
        self.assertEqual(cohort["induced"]["events"], ["e1"])
        self.assertEqual(cohort["empty"]["all"]["avoided"], 1)
        self.assertEqual(cohort["latest"]["all"]["avoided"], 0)
        with self.assertRaisesRegex(ValueError, "unpaid"):
            collective(full, [dict(record, induced=["outsider"])], expected, table, [[2, 3]])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            collective(full, [record, record], expected, table, [[2, 3]])

    def test_different_sources_do_not_imply_a_different_effect(self):
        a = dict(sources=["a"], rivals=[], guards=[], evidence=[dict(value=2, sources=["a"])])
        b = dict(a, sources=["a", "b"], evidence=[dict(value=2, sources=["a", "b"])])
        self.assertEqual(shape_changes({"x": a}, {"x": b}),
                         dict(removed=0, introduced=0, rebound=0, supported=1))
        self.assertEqual(shape_changes({"x": a}, {"x": dict(b, guards=[[0, 0, 1]])})["rebound"], 1)

    def test_intermediate_services_never_borrow_an_unavailable_payment_or_endpoint(self):
        endpoint = dict(phase=0, members=[[0, 0]], value=1)
        prior = dict(phase=1, members=[[0, 0]], value=3)
        expected = dict(phase=1, members=[[0, 0], [1, 0]], value=2)
        unavailable = dict(phase=3, members=[[0, 0]], value=1)
        old = {"a": endpoint, "x": prior}
        full = {"a": endpoint, "y": expected, "z": unavailable}
        forecast = np.array([[1, 2]])
        paid = phases(old, full, forecast, [[[2, 4]], [[1, 2]]])
        self.assertEqual(paid["common"], dict(reads=1, unknown=0, previous=1, updated=0, avoided=1))
        self.assertEqual(paid["new"], dict(reads=1, unknown=1, hold=1, claimed=1, avoided=0))
        self.assertEqual(paid["lost"]["reads"], 0)
        with self.assertRaisesRegex(ValueError, "overlap"):
            phases(old, dict(full, duplicate=prior), forecast, [[[2, 4]], [[1, 2]]])

    def test_shared_signed_phases_are_measured_once_not_reused_as_control_authority(self):
        phase = dict(id="p", members=[[0, 0], [1, 0]], phase=1, prior=1, value=2, sources=["e"])
        contract = dict(selected=[1, -1, -1], predictions=[dict(command=[1, -1, -1], effects=[phase])])
        uses = [dict(id="p", phase=1, members=[point], expected=2, actual=v)
                for point, v in zip(phase["members"], [2, 3])]
        checks = [dict(id="p", phase=1, members=phase["members"], value=2, observed=[2, 3])]
        self.assertEqual(matched_phases(contract, [phase], uses, checks), 2)
        for invalid in ([], uses[:1], [uses[0], uses[0]], [uses[0], dict(uses[1], actual=None)]):
            with self.assertRaisesRegex(ValueError, "receipt"):
                matched_phases(contract, [phase], invalid, checks)
        with self.assertRaisesRegex(ValueError, "different source"):
            matched_phases(contract, [dict(phase, sources=["x"])], uses, checks)
