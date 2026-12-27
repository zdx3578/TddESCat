"""The same reading can decide contradictory conditions without granting control."""
from copy import deepcopy
from unittest import TestCase

from scripts.v21_question_readings import local_motion_votes


class MotionVotes(TestCase):
    def setUp(self):
        self.event = dict(action={"id": 4}, before_ref="b", event_id="r", completion="confirmed")
        self.frame = dict(frame=[[[0, 1, 1, 0], [0, 0, 0, 0]]], state="NOT_FINISHED", game_id="test",
                          guid="g", levels_completed=0, available_actions=[4])
        self.declared = {}
        self.rows = []
        self.frozen = {}
        self.prediction = dict(event_reads=["b"], predicted_values=self.frozen, query_scope=["claim-p", "claim-n"])
        for ref, yes in (("n", False), ("p", True)):
            shared = dict(channel="translation-1-0", definition="d", context="c", qualification="q", query_ref=ref,
                          semantic_digest="s", definition_version="v", window="final", phase=-1)
            declaration = dict(shared, action=self.event["action"], value=[0, 0], holds=yes,
                               guard="proven" if yes else "disproven", semantics="sufficient" if yes else "total",
                               reads=["b"], operand=[[1, 0, 1], [2, 0, 1]], before_ref="b", port=1)
            self.declared[ref] = declaration
            self.frozen["claim-"+ref] = deepcopy(declaration)
            verdict = "supported" if yes else "refuted"
            self.rows.append(dict(shared, independent=False, status=verdict, agreement=verdict, raw_value=[0, 0],
                                  raw_effect=True, actual=[0, 0], observable=True, observation_reason="observed",
                                  event="r", joint_status="established",
                                  applicability="applicable" if yes else "inapplicable"))

    def votes(self, after=None):
        return local_motion_votes(set(self.declared), self.declared, {"effect_query_checks": self.rows},
                                  self.prediction, self.event, self.frame, after or self.frame)

    def test_exact_observable_only(self):
        self.assertEqual(self.votes(), {"n": "refuted", "p": "supported"})
        self.assertEqual(self.votes(dict(self.frame, levels_completed=1)), {})
        self.assertEqual(self.votes(dict(self.frame, frame=[[[1, 1, 1, 0], [0, 0, 0, 0]]])), {})
        self.declared["n"]["semantics"] = "sufficient"
        self.assertEqual(self.votes(), {"p": "supported"})

    def test_failed_joint_motion_requires_a_measured_local_failure(self):
        for row in self.rows:
            row.update(joint_status="refuted")
        self.assertEqual(self.votes(), {})
        for ref, declaration in self.declared.items():
            declaration.update(value=[1, 0])
            self.frozen["claim-"+ref] = deepcopy(declaration)
        for row in self.rows:
            status = "refuted" if row["query_ref"] == "p" else "supported"
            row.update(status=status, agreement=status, raw_effect=False)
        self.assertEqual(self.votes(), {"n": "supported", "p": "refuted"})
        self.assertEqual(self.votes(dict(self.frame, levels_completed=1)), {})
        for row in self.rows:
            row.update(joint_status="unresolved")
        self.assertEqual(self.votes(), {})
        self.rows[0].update(joint_status="refuted", actual=[-1, 0])
        with self.assertRaises(ValueError):
            self.votes()
        self.rows[0].update(actual=[0, 0])
        self.declared["n"]["joint_prediction"] = {"rows": []}
        self.assertEqual(self.votes(), {})

    def test_damaged_evidence(self):
        for change in (dict(status="supported"), dict(event="other"), dict(raw_effect=False),
                       dict(actual=[0, 1]), dict(applicability="applicable")):
            saved = self.rows[0]
            self.rows[0] = dict(saved, **change)
            with self.assertRaises(ValueError):
                self.votes()
            self.rows[0] = saved
        self.frozen["claim-p"]["holds"] = False
        with self.assertRaises(ValueError):
            self.votes()

    def test_unknown_count_with_an_observed_contrary_sibling(self):
        from scripts.v21_question_readings import counterexample_ports, checked_missing_count, joint_count_owners
        sibling = self.declared["p"]
        sibling.update(value=[1, 0])
        self.frozen["claim-p"] = deepcopy(sibling)
        motion = self.rows[1]
        motion.update(joint_status="refuted", status="unknown", agreement="unknown", raw_effect=False)
        count = dict(sibling, channel="count-u", port=2, query_ref="count", numeric_scope="u", value=3,
                     source_slice=None, binding=None)
        self.declared["count"] = count
        self.frozen["claim-count"] = deepcopy(count)
        missing = dict(motion, channel="count-u", query_ref="count", observable=False,
                       observation_reason="local_receipt_incomplete", raw_value=None, actual=None, raw_effect=None)
        scope = dict(family="count", source=dict(include_displays=False))
        keys = set(self.frozen)
        frame = self.frame["frame"][-1]

        def check(rows, after=frame):
            proofs = counterexample_ports(self.declared, rows, self.frozen, self.event, keys, {"b"}, frame, after)
            return checked_missing_count(count, self.frozen["claim-count"], missing, self.event, keys,
                                         {"b"}, scope, joint_count_owners(self.declared.values()), proofs)

        self.assertEqual(check([missing, motion]), "unknown")
        backup = dict(sibling, port=3, query_ref="backup")
        self.declared["backup"] = backup
        self.frozen["claim-backup"] = deepcopy(backup)
        keys.add("claim-backup")
        other = dict(motion, query_ref="backup")
        for order in ([motion, missing, other], [other, missing, motion]):
            ports = counterexample_ports(self.declared, order, self.frozen, self.event, keys, {"b"}, frame, frame)
            self.assertEqual(ports, {("v", "s", "c"): {1: {"p"}, 3: {"backup"}}})
        self.assertEqual(check([other, missing]), "unknown")
        self.assertEqual(check([motion, missing]), "unknown")
        self.assertEqual(check([dict(motion, independent=True, status="refuted", agreement="refuted"), missing]),
                         "unknown")
        with self.assertRaises(ValueError):
            check([missing])
        with self.assertRaises(ValueError):
            check([missing, motion], [[0, 0, 1, 1], [0, 0, 0, 0]])
        for field, value in (("context", "other"), ("definition_version", "old"), ("semantic_digest", "x"),
                             ("port", 2), ("value", [0, 0])):
            with self.subTest(field=field):
                original = sibling[field]
                sibling[field] = self.frozen["claim-p"][field] = value
                with self.assertRaises(ValueError):
                    check([missing, dict(motion, **{field: value})])
                sibling[field] = self.frozen["claim-p"][field] = original
        for bad in (dict(actual=3), dict(raw_effect=True), dict(status="refuted"), dict(joint_status="established"),
                    dict(independent=True)):
            with self.subTest(bad=bad):
                saved = missing.copy()
                missing.update(bad)
                with self.assertRaises(ValueError):
                    check([motion, missing])
                missing.update(saved)
