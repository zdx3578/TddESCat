"""Finite reading sets and version graphs, without dispatch or game fixtures."""

import unittest

from scripts.v14_public_validation import semantic_digest
from scripts.v18_object_stability import (
    check_stability_dispatch, phase_reading, reader_scope, stability_contract, stability_outcomes,
)


def probe(index, group, result, *, outside=True, question="q", identity="v", missing=False):
    complete = not missing and result != "unread"
    return dict(identity=identity, version=identity, event=index, question=question, group=group,
                stage="ordered_phase", purpose="contrast", source="s", issued_at="i", scope="context", action="a",
                source_outside=outside, result=result, missing=[] if complete else [0],
                consumer=index+question if complete else None)


def readings(*rows, index=None, revisions=()):
    return dict(source=dict(event=index or rows[0]["event"]), stability=dict(version=1, rows=rows),
                revisions=revisions)


class ObjectStabilityTests(unittest.TestCase):
    def test_contract_is_strict_and_legacy_keeps_its_original_shape(self):
        key = "action_object_stability_version"
        check_stability_dispatch({}, stability_contract({}))
        session = dict(action_object_contract_version=6, cognitive_closure_version=29)
        self.assertEqual(stability_contract(dict(session, **{key: 1})), 1)
        check_stability_dispatch({key: 1}, 1)
        for invalid in (None, False, True, 1.0, 2):
            with self.assertRaises(ValueError):
                stability_contract(dict(session, **{key: invalid}))
            with self.assertRaises(ValueError):
                check_stability_dispatch({key: invalid}, 1)
        for decision, version in (({}, 1), ({key: 1}, 0)):
            with self.assertRaises(ValueError):
                check_stability_dispatch(decision, version)
        for stale in (dict(action_object_contract_version=5), dict(cognitive_closure_version=28)):
            with self.assertRaises(ValueError):
                stability_contract({**session, **stale, key: 1})

    def test_partial_phase_can_refute_but_cannot_fully_support(self):
        expected = ["a", "b"]
        self.assertEqual(phase_reading(expected, expected), ("supported", []))
        self.assertEqual(phase_reading(expected, None), ("unread", [0, 1]))
        self.assertEqual(phase_reading(expected, [None, "b"]), ("unread", [0]))
        self.assertEqual(phase_reading(expected, ["b", None]), ("refuted", [1]))
        for invalid in ([], ["a"], ["a", "b", None]):
            with self.assertRaises(ValueError):
                phase_reading(expected, invalid)

    def test_training_union_binds_the_issued_version_and_current_reader(self):
        read = dict(model="m", context="c", origin="o", unit="u", version="v", scope="s", expected=["a"],
                    action="command", reads=["source", "issued"])
        phase = dict(reason="test", public_query=dict(sources=[dict(before="a", event="b")]))
        role = dict(reason="verify", role_binding_probe=dict(reads=["a"], validation=dict(reads=["b"])))
        groups = dict(source="g", issued="g", earlier="h", a="k", b="k")

        def scope(contract, reader=read, group="h"):
            return reader_scope(contract, reader, dict(training={"earlier"}), "public_query" in contract,
                                group, groups, semantic_digest)

        for request in (phase, role):
            for group in ("g", "h", "k"):
                current = scope(request, group=group)
                self.assertFalse(current["source_outside"])
                self.assertEqual(current["source_groups"], ["g", "h", "k"])
            self.assertTrue(scope(request, group="new")["source_outside"])
            for field in ("version", "action", "scope", "expected", "context", "unit"):
                changed = scope(request, dict(read, **{field: "other"}))
                self.assertNotEqual(changed["identity"], current["identity"])
        self.assertNotEqual(scope(phase)["identity"], scope(role)["identity"])
        self.assertEqual(scope(phase)["stage"], "endpoint_phase")
        self.assertEqual(scope(phase, dict(read, expected=["a", "b"]))["stage"], "ordered_phase")
        self.assertEqual(scope(role)["stage"], "joint_role_final")
        self.assertNotEqual(scope(role)["identity"], scope(dict(role, control_use={}))["identity"])

    def test_repeats_and_multiple_readers_are_one_group_not_extra_votes(self):
        rows = [readings(probe("1", "a", "supported"), probe("1", "a", "supported", question="other")),
                readings(probe("2", "a", "supported")), readings(probe("3", "b", "unread")),
                readings(probe("4", "b", "supported")), readings(probe("5", "c", "refuted", missing=True)),
                readings(probe("6", "d", "refuted")), readings(probe("7", "d", "supported"))]
        result = stability_outcomes(rows, whole_prefix=True)
        self.assertEqual((result["probes"], result["consumers"]), (8, 6))
        scope, = result["scopes"]
        outside = scope["outside"]
        self.assertEqual(scope["events"]["a"], ["1", "2"])
        self.assertEqual(outside["outcomes"], dict(a="supported", b="unread", c="refuted", d="mixed"))
        self.assertEqual(outside["support_rate"], 1/4)
        self.assertEqual(outside["unresolved_rate"], 1/2)
        self.assertEqual(outside["decidable_support_rate"], 1/2)
        self.assertFalse(result["independent_sampling"])
        with self.assertRaises(ValueError):
            stability_outcomes(rows + rows[:1])

    def test_overlap_never_cherry_picks_the_first_support(self):
        rows = [readings(probe("1", "a", "supported")), readings(probe("2", "a", "refuted", outside=False)),
                readings(probe("3", "a", "supported", identity="w"))]
        old, new = stability_outcomes(rows)["scopes"]
        self.assertEqual(old["overlap"]["outcomes"], dict(a="mixed"))
        self.assertEqual(old["required"]["unresolved_rate"], 1)
        for key in ("support_rate", "decidable_support_rate", "unresolved_rate"):
            self.assertIsNone(old["outside"][key])
        self.assertEqual(new["outside"]["support_rate"], 1)

    def test_withdrawal_across_checkpoints_needs_an_original_consumer(self):
        earlier = readings(probe("a", "g", "supported"))
        withdrawal = dict(consumer="aq", version="v", withdrawn_at="b", superseded_by="w")

        def later(**changes):
            revision = dict(issued_at="b", version="w", source="s", withdrawals=[dict(withdrawal, **changes)])
            return readings(index="b", revisions=[revision])

        self.assertEqual(stability_outcomes([later()])["prior_window_withdrawals"], [withdrawal])
        self.assertEqual(stability_outcomes([earlier])["scopes"][0]["unwithdrawn"], ["aq"])
        scope, = stability_outcomes([earlier, later()], whole_prefix=True)["scopes"]
        self.assertEqual(scope["outside"]["outcomes"], {"g": "supported"})
        self.assertEqual(scope["unwithdrawn"], [])
        self.assertEqual(scope["withdrawals"], [withdrawal])
        for invalid in ([later()], [later(), earlier], [earlier, later(), later()],
                        [earlier, later(version="x")], [earlier, later(consumer="unknown")],
                        [earlier, later(withdrawn_at="a")], [earlier, later(superseded_by="x")]):
            with self.assertRaises(ValueError):
                stability_outcomes(invalid, whole_prefix=True)
