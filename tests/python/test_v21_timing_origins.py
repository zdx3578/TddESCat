from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.v14_effect_alternatives import ConfirmationGroups
from scripts.v21_timing_effects import interventions, reset_condition, TimingAudit
from scripts.v21_timing_probes import settle, verify_service
from tests.bench.v21_timing_prefix import recheck
from tests.bench.v21_temporal_options import replay
from tests.python.test_v21_timing_probes import dispatch


class InitialConditionTests(unittest.TestCase):
    def test_later_contact_guard_cannot_rewrite_an_earlier_hypothesis(self):
        from scripts.v21_response_operator import Screen, forecast
        part = dict(mode="advance", kind="translation", writes=[[1, 2, 3, 4]])
        frozen = []

        def revise(parts, *_args, **_kwargs):
            parts[0]["writes"][0][-1] = 8
            parts[0].update(mode="unknown", writes=[])

        with patch("scripts.v21_response_operator.primary_parts", return_value=[part]), \
                patch("scripts.v21_response_operator.guards.apply", side_effect=revise), \
                patch("scripts.v21_response_operator.composite.extend"), \
                patch("scripts.v21_response_operator.permutations.extend", return_value=None):
            forecast([], "before", Screen([[0]*6 for _ in range(6)]), (2, -1, -1),
                     version=6, timing=frozen)
        self.assertEqual(frozen, [dict(mode="advance", writes=((1, 2, 3, 4),))])
        self.assertEqual(part["mode"], "unknown")

    def test_unknown_is_a_property_of_each_reader(self):
        initial = dict(event="z", child="a")
        known = ConfirmationGroups(a="first", b="second", c="third")
        self.assertEqual(interventions(known, "b", ["z", "a"], initial), "separate")
        self.assertEqual(interventions(known, "b", ["z", "a"], None), "unknown")
        self.assertEqual(interventions(known, "b", ["z", "a", "missing"], initial), "unknown")
        self.assertEqual(interventions(known, "b", ["z", "a", "b"], initial), "overlap")
        self.assertEqual(interventions(known, "b", [], initial), "unknown")
        for bad in (["z"], ["z", "a", "z"], ["z", "c"]):
            with self.assertRaises(ValueError):
                interventions(known, "b", bad, initial)
        for version in (True, 0, 2):
            with self.assertRaises(ValueError):
                TimingAudit.inputs(dict(timing_origin_version=version, timing_effect_version=1), {}, {}, False, 50)

    def test_reset_binding_and_prior(self):
        common = dict(completion="confirmed", version_refs=dict(game="g"), intervention_group="id")
        prior = dict(game_id="g", guid="id")
        source = dict(common, event_id="z", sequence=2, action=dict(id=0),
                      response_blob="resp", request_sha256="sent")
        child = dict(common, event_id="a", before_ref="z", sequence=3, action=dict(id=1))
        self.assertEqual(reset_condition(source, child, prior)["child"], "a")
        self.assertIsNone(reset_condition(source, dict(child, before_ref="b"), prior))
        for modified in (dict(source, action=dict(id=3)), dict(source, intervention_group="other"),
                         dict(source, sequence=3), dict(source, completion="sent")):
            with self.assertRaises(ValueError):
                reset_condition(modified, child, prior)

    def test_conditional_disagreement_does_not_sign_control(self):
        offers, decision, check, event, prior, after, groups = dispatch()
        del groups["s1"]
        initial = dict(event="s1", child="s2")
        args = decision["timing_experiment"], event, prior, after, groups
        proof = settle(*args, initial=initial)
        self.assertEqual([proof["origin"], proof["intervention"]], ["unknown", "separate"])
        self.assertEqual(proof["conditional_excluded"], ["cadence", "lag"])
        self.assertFalse(proof["excluded"] or proof["control"])
        check["timing_experiment"] = proof
        verify_service(offers, decision, check, event, prior, after, groups, Counter(), initial=initial)
        del groups["s3"]
        with self.assertRaises(ValueError):
            verify_service(offers, decision, check, event, prior, after, groups, Counter(), initial=initial)
        self.assertFalse(settle(*args, initial=initial)["conditional_excluded"])

    @unittest.skipUnless(os.getenv("TDDE_TIMING_ORIGINS"), "requires original receipt run and both Julia projections")
    def test_original_reset_and_ordinary_bindings(self):
        root = Path(os.environ["TDDE_TIMING_ORIGINS"])
        path = root / "handoff86-normal"
        rows = json.loads((root / "origin88a.json").read_bytes())[4]
        checked = recheck(path, rows, origins=True, native=True)
        self.assertGreater(checked["models"]["direct"]["intervention_separate"], 0)
        options = json.loads((root / "opts88a.json").read_bytes())[0]
        self.assertEqual(replay(path, options, origins=True)[-1][-2:], ("separate", ["cadence", "lag"]))
        for field in ("request", "response", "child", "event"):
            changed = deepcopy(rows)
            changed["rows"][1]["contract"]["initial"][field] = "foreign"
            with self.assertRaises(ValueError):
                recheck(path, changed, origins=True)
