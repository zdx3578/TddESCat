"""Independent predecessor-only verification of public click mapping."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v14_click_binding import checked_click_binding, click_partition
from scripts.v14_public_validation import program_command_support
from scripts.v19_action_coverage import click_evidence
from scripts.v21_click_grid import check_grid, check_grid_protocol, compact_grid, public_grid, screen_point
from tests.bench.v14_numeric_process import digest


def click(x, y):
    return dict(id=6, x=x, y=y)


def candidate(a, n):
    return dict(action=a, question=f"q{n}", source="experiment", reason="probe", ready=True)


class ClickGrid(unittest.TestCase):
    def setUp(self):
        self.frame = [[0] * 15 for _ in range(10)]
        for y in range(2, 6):
            for x in range(3, 7):
                self.frame[y][x] = 3
        self.command = click(4, 4)
        actions = [self.command, click(0, 0), self.command, click(63, 63), click(5, 5)]
        self.candidates = [candidate(a, i) for i, a in enumerate(actions)]
        self.parts = click_partition(self.frame)
        self.grid = public_grid("prior", self.parts, self.candidates, self.command)
        self.domain = dict(grid_to_screen=compact_grid(self.grid, self.command))
        self.decision = dict(click_binding_domain=self.domain, task_arbitration=dict(candidates=self.candidates))

    def audit(self, report=None, *, expand=False):
        return check_grid(self.domain, "prior", self.parts, self.decision, self.command, report, expand=expand)

    def test_duplicate_readers_ambiguous_units_and_unread(self):
        report = {}
        frozen = self.audit(report)
        self.assertNotIn("details", report)
        self.assertEqual((frozen["point_count"], frozen["reader_count"], frozen["multi_unit"]), (4, 5, 2))
        self.assertEqual(frozen["counts"], dict(object=2, background=1, ambiguous=0, unread=1))
        self.assertEqual(frozen["address"]["readers"], [1, 3])
        self.assertEqual(frozen["address"]["basis"]["units"], [1, 2, 4])
        self.assertEqual(frozen["address"]["mappings"][-1],
                         dict(unit=4, offset=[1, 2], denominator=4, remainder=[0, 0], cell=[0, 0]))
        self.audit(report, expand=True)
        self.assertEqual(report["details"], self.grid)
        outside = report["details"]["points"][-1]
        self.assertEqual((outside["inverse"], outside["root"], outside["mappings"]), ("unread", None, []))
        self.assertFalse(any(k in report for k in ("grant", "control", "authorization", "private_grid_mapping")))

    def test_transfer_uses_its_own_arbitration_and_frozen_only_rebuilds_the_hit(self):
        self.decision["query_arbitration"] = self.decision.pop("task_arbitration")
        self.assertEqual(self.audit()["reader_count"], 5)
        del self.decision["query_arbitration"]
        with self.assertRaises(ValueError):
            self.audit()
        self.domain.clear()
        selected_only = self.audit()
        self.assertEqual((selected_only["point_count"], selected_only["reader_count"]), (1, 0))

    def test_point_without_click_dispatch(self):
        no_click = dict(id=2)
        proof = compact_grid(public_grid("prior", self.parts, self.candidates, no_click), no_click)
        self.assertEqual(proof["point_count"], 4)
        self.assertIsNone(proof["address"])
        with self.assertRaises(ValueError):
            public_grid("prior", self.parts, [candidate(click(True, 1), 1)], self.command)

    def test_tampered_inverse_frames_and_unselected_readers(self):
        summary = self.domain["grid_to_screen"]
        address = summary["address"]
        basis, ratio = address["basis"], address["mappings"][-1]
        for row, key, value in (
            (summary, "before", "later"), (summary, "direction", "rotate"), (summary, "seal", "changed"),
            (address, "inverse", "background"), (address, "root", 0), (address, "readers", [1]),
            (basis, "units", [4]), (basis, "origin", [1, 3]), (basis, "pigment", 7),
            (ratio, "denominator", 0), (ratio, "unit", True), (ratio, "cell", [0, 1]),
            (ratio, "remainder", [0, False]), (ratio, "offset", [2, 1]),
            (self.candidates[-1], "question", "later"), (self.candidates[-1], "action", click(1, 1)),
        ):
            with self.subTest(key=key):
                old, row[key] = row[key], value
                with self.assertRaises(ValueError):
                    self.audit()
                row[key] = old
        self.frame[2][3] = 0
        self.parts = click_partition(self.frame)
        with self.assertRaises(ValueError):
            self.audit()

    def test_old_domains_reconstruct_without_promoting_the_evidence(self):
        session = dict(click_binding_version=1, click_grid_version=1)
        check_grid_protocol(session, self.decision)
        with self.assertRaises(ValueError):
            check_grid_protocol({}, self.decision)
        with self.assertRaises(ValueError):
            check_grid_protocol(dict(session, click_grid_version=True), self.decision)
        del self.domain["grid_to_screen"]
        with self.assertRaises(ValueError):
            check_grid_protocol(session, self.decision)
        check_grid_protocol({}, self.decision)
        report = {}
        self.audit(report)
        self.assertEqual(report["evidence"], "reconstructed")
        self.assertEqual(self.domain, {})

    def test_exact_transfer_requires_both_axes_and_same_local_role(self):
        source = dict(offset=[1, 2], denominator=4, geometry=digest([[0, 0]]), appearance=digest([[0, 0, 3]]))
        self.assertIsNotNone(program_command_support(self.frame, self.command, source))
        self.assertEqual(screen_point([10, 2], 8, [1, 2], 4), [12, 6])
        for num in ([1, 2], [2, 1]):
            self.assertIsNone(screen_point([3, 2], 2, num, 4))
        for change in (dict(offset=[True, 2]), dict(denominator=0), dict(denominator=1.0),
                       dict(denominator=True), dict(denominator=3), dict(direction="rotate"),
                       dict(geometry="other"), dict(appearance="other")):
            self.assertIsNone(program_command_support(self.frame, self.command, dict(source, **change)))
        self.assertIsNone(screen_point([63, 1], 4, [1, 1], 4))
        self.frame[4][4] = 0
        self.assertIsNone(program_command_support(self.frame, self.command, source))

    @unittest.skipUnless(os.environ.get("TDDE_CLICK_GRID"), "Optional Julia click-grid fixture")
    def test_julia_dispatch_replays_against_before_only(self):
        case = json.loads(Path(os.environ["TDDE_CLICK_GRID"]).read_bytes())
        prior, action, domain = case["prior"], case["action"], case["domain"]
        decision = dict(action=action, click_binding_domain=domain, task_arbitration=dict(candidates=case["candidates"]))
        event = dict(before_ref="e1", event_id="e2", action=action, dispatch=dict(before_frame_sha256="before"))
        phases = [dict(phase=0, reason="observed", pigment=3, pixel="held", component="held")]
        check = dict(click_binding=dict(event="e2", before="e1", selected=domain["selected"],
                                        partition=domain["partition"], phases=phases))
        grid = {}
        trace = checked_click_binding(decision, check, event, prior, deepcopy(prior), required=True, grid_report=grid)
        address = click_evidence(trace, event, grid)
        self.assertEqual(address["grid_to_screen"]["evidence"], "frozen")
        self.assertIsNone(address["private_grid_mapping"])
        for point in (action, click(12, 6)):
            self.assertIsNotNone(program_command_support(prior["frame"][-1], point, case["contract"]))
        domain["grid_to_screen"]["address"]["basis"]["units"].pop()
        with self.assertRaises(ValueError):
            checked_click_binding(decision, check, event, prior, prior, required=True)
