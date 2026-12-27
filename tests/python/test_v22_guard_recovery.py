"""Recompute the complete guard reranking and the first accepted term in both runs."""
from copy import deepcopy
import json
from pathlib import Path
from unittest import TestCase

from tests.bench.v14_numeric_process import check_guard_witness_closure, digest
from tests.bench.v21_phase_rebinding import check_guard_phases


class LocalGuards(TestCase):
    def setUp(self):
        raw = json.loads((Path(__file__).parents[1] / "fixtures/v22_guard_recovery.json").read_bytes())
        self.observations = {k: dict(frame=[v], available_actions=[1, 2], game_id="scene", guid="s",
                                     levels_completed=0) for k, v in raw["frames"].items()}
        self.events = {}
        for key in raw["frames"]:
            self.events[key] = dict(before_ref=None, action=dict(id=0))
            self.events[key.removeprefix("before")] = dict(before_ref=key, action=dict(id=1), completion="confirmed")
        for record in raw["pair"]:
            self.assertEqual(digest(record["certificate"]), record["certificate_sha256"])
        self.before, self.after = (item["certificate"] for item in raw["pair"])

    def check(self, cert):
        check_guard_witness_closure(cert)
        return check_guard_phases(cert, self.events, self.observations.__getitem__)

    def test_same_competition_and_first_program(self):
        check_guard_witness_closure(self.before)
        a, b = ([c["entry"]["stable_id"] for c in cert["candidates"]] for cert in (self.before, self.after))
        self.assertCountEqual(a, b)
        self.assertEqual(self.after["role_recall"]["prior_events"], [c["event_ref"] for c in self.before["comparison"]])
        self.assertEqual(self.check(self.after), dict(query=3, inspected=2, first=b[0]))
        self.assertEqual(a[0], b[0])

    def test_partial_permutations_and_control_fail(self):
        attacks = dict(query=1, positions=[1, 1], order=[1, 2], ties=[2], prior_events=["b", "a", "c"],
                       first_valid="missing", control=True)
        for key, value in attacks.items():
            with self.subTest(field=key), self.assertRaises(ValueError):
                cert = deepcopy(self.after)
                cert["role_recall"][key] = value
                self.check(cert)
        for key in ("event_ref", "before_ref", "verdict"):
            with self.subTest(source=key), self.assertRaises(ValueError):
                cert = deepcopy(self.after)
                cert["comparison"][0][key] = cert["comparison"][1][key]
                self.check(cert)

    def test_evidence_controls_recall(self):
        for key in ("a", "b", "c"):
            with self.subTest(source=key), self.assertRaises(ValueError):
                self.events[key]["completion"] = "unconfirmed"
                self.check(self.after)
            self.events[key]["completion"] = "confirmed"
        for view in self.after["incidence_views"]:
            view["operands"][0]["support"][0][-1] = 8
        with self.assertRaises(ValueError):
            self.check(self.after)

    def test_phase_rank_uses_preaction_context(self):
        frame = self.observations["beforec"]["frame"][-1]
        frame[2][2], frame[2][4] = 0, 2
        with self.assertRaises(ValueError):
            self.check(self.after)

    def test_skipped_occurrence_can_close_or_expand_the_question(self):
        cert = self.after
        self.events["befored"] = dict(before_ref=None, action=dict(id=0))
        self.events["d"] = dict(before_ref="befored", action=dict(id=2), completion="confirmed")
        cert["comparison"].append(dict(cert["comparison"][2], event_ref="d", before_ref="befored"))
        cert["recalled_events"].append("d")
        cert["role_recall"]["prior_events"].append("d")
        for view in cert["incidence_views"]:
            view["operands"].append(dict(view["operands"][2], event="d", before="befored"))
        self.observations["befored"] = self.observations["beforec"]
        self.assertEqual(check_guard_phases(cert, self.events, self.observations.__getitem__)["inspected"], 2)
        self.events["d"]["action"] = dict(id=1)
        with self.assertRaisesRegex(ValueError, "exact guard binding"):
            check_guard_phases(cert, self.events, self.observations.__getitem__)
        self.observations["befored"] = self.observations["beforea"]
        for view in cert["incidence_views"]:
            view["operands"][-1]["support"] = [[2, 2, 9]]
        with self.assertRaisesRegex(ValueError, "omitted guard binding"):
            check_guard_phases(cert, self.events, self.observations.__getitem__)
