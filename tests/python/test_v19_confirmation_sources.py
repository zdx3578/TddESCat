import json
import unittest
from unittest.mock import patch

from scripts import v19_retrospective

from scripts.v14_effect_alternatives import (
    confirmation_groups, outside_confirmation_sources, record_confirmation_group, source_assessment,
)
from scripts.v14_role_binding import role_state
from scripts.v18_object_stability import stability_outcomes


class ConfirmationSources(unittest.TestCase):
    def setUp(self):
        self.groups = confirmation_groups(dict(confirmation_source_version=1, action_object_stability_version=1))
        self.groups.update(a="one", b="two", repeat="two", missing=None)

    def test_partial_sources(self):
        for event, sources, expected in (
            ("a", ["b"], "separate"), ("b", ["a", "missing"], "unknown"), ("absent", [], "unknown"),
            ("b", ["repeat", "absent"], "overlap"), ("missing", ["missing"], "overlap"),
        ):
            proof = source_assessment(self.groups, event, sources)
            self.assertEqual(proof["source_status"], expected)
            self.assertEqual(outside_confirmation_sources(self.groups, event, sources), expected == "separate")
        self.assertTrue(outside_confirmation_sources(confirmation_groups({}), "old", ["older"]))
        with self.assertRaises(ValueError):
            confirmation_groups(dict(confirmation_source_version=True, action_object_stability_version=1))

    def test_empty_training_is_not_independent(self):
        groups = confirmation_groups(dict(confirmation_source_version=2, action_object_stability_version=1))
        groups.update(self.groups)
        self.assertFalse(outside_confirmation_sources(groups, "a", iter(())))
        self.assertEqual(source_assessment(groups, "a", [])["source_status"], "unknown")
        self.assertTrue(outside_confirmation_sources(groups, "a", iter(["b"])))
        self.assertTrue(outside_confirmation_sources(self.groups, "a", iter(())))
        self.assertEqual(source_assessment(self.groups, "a", [])["source_status"], "separate")
        self.assertFalse(outside_confirmation_sources(groups, "a", iter(["b", "a"])))

    def test_absent_receipt_cannot_supply_a_group(self):
        event = dict(event_id="x", action=dict(id=1), before_ref="a")
        check = dict(coverage=dict(confirmation_group=None), public_relation_feedback=dict(confirmation_group=None))
        record_confirmation_group(self.groups, event, {}, check, None)
        self.assertIsNone(self.groups["x"])
        check["coverage"]["confirmation_group"] = "x"
        with self.assertRaises(ValueError):
            record_confirmation_group(self.groups, event, {}, check, None)
        plan = dict(repeat_confirmation=dict(group="x", before_ref="a", action=event["action"]))
        with self.assertRaises(ValueError):
            record_confirmation_group(self.groups, dict(event, event_id="y"), plan,
                                      dict(check, repeat_confirmation=dict(origin="x")), None)

    def test_read_only_replay_uses_receipts_even_if_decisions_are_absent(self):
        events = {key: dict(event_id=key, action=dict(id=int(key != "reset")), response_blob=key)
                  for key in ("reset", "first", "alias", "unconfirmed")}
        capture = dict(public=None, receipts=[dict(event=k, response_sha256=k) for k in events],
                       confirmed_origins={"first": "first", "alias": "first"},
                       summary=dict(game_id="fixture", origin=dict(status="verified_bounded_launch")))

        def event_only(public, name):
            self.assertEqual(name.parent.name, "events")
            return json.dumps(events[name.stem]).encode(), None

        with (patch.object(v19_retrospective, "read_public_file", side_effect=event_only),
              patch.object(v19_retrospective, "public_blob", return_value=b"{}"),
              patch.object(v19_retrospective, "run_discovery_julia", return_value={}) as runner,
              patch.object(v19_retrospective, "validate_replay") as validate):
            v19_retrospective.replay_discovery(capture)
        self.assertEqual([r["group"] for r in runner.call_args.args[1]["records"]],
                         [None, "first", "first", None])
        groups = validate.call_args.args[2]
        for ref in ("reset", "alias", "unconfirmed"):
            self.assertFalse(outside_confirmation_sources(groups, "first", [ref]))

    def test_missing_role_and_stability_groups(self):
        trials = [dict(group=g, possible=[[1, 1]], status="distinguished") for g in ("a", None)]
        self.assertFalse(role_state(trials, [[1, 1]])["distinct_groups"])
        row = dict(identity="i", stage="ordered_phase", purpose={}, source="a", issued_at="a", version="v",
                   scope="s", action={}, missing=[], consumer=None, result="supported", source_outside=False,
                   source_status="unknown", question="q")
        units = [dict(source=dict(event=e), revisions=[], stability=dict(version=1, rows=[dict(row, event=e, group=g)]))
                 for e, g in (("b", "two"), ("missing", None))]
        scope = stability_outcomes(units)["scopes"][0]
        self.assertEqual((scope["required"]["total"], scope["outside"]["total"], scope["overlap"]["total"]), (1, 0, 0))
        self.assertEqual(scope["ungrouped"], ["missing"])
        self.assertEqual(scope["unknown_groups"], ["two"])
