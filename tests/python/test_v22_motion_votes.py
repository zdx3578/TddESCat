"""The same reading can decide contradictory conditions without granting control."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.v21_question_readings import local_motion_votes
from scripts.v22_growth_readers import dependent_motions, measured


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

    def partial(self):
        # The first component moves. There are two identical other members
        # before dispatch, one of which disappears. No new target identifies it.
        base = dict(self.frame, frame=[[[1, 1, 0, 2, 0, 2], [0] * 6]])
        result = dict(self.frame, frame=[[[0, 0, 0, 2, 0, 2], [1, 1, 0, 0, 0, 0]],
                                         [[0, 0, 0, 0, 0, 2], [1, 1, 0, 0, 0, 0]]])
        evidence = dict(action=self.event["action"], before_ref="b", event_ref="r", complete=False,
                        alternatives=["intermediate_frames_require_separate_interpretation"],
                        public_delta=dict(response_trace=[dict(changed_pixels=n, response_frame=i)
                                                         for i, n in enumerate((4, 1))]),
                        effects=[dict(family="translation", before=[[0, 0, 1], [1, 0, 1]],
                                      after=[[0, 1, 1], [1, 1, 1]], values=[0, 1],
                                      changed=[[0, 0], [0, 1], [1, 0], [1, 1]],
                                      context=dict(unmatched_before=1, stationary=0))])
        for i, row in enumerate(self.rows):
            name = "translation-3-0" if i else "translation-0-0"
            ref = row["query_ref"]
            declaration = self.declared[ref]
            declaration.update(channel=name, port=i+1, operand=[[3, 0, 2]] if i else evidence["effects"][0]["before"])
            self.frozen["claim-"+ref] = deepcopy(declaration)
            value = None if i else [0, 1]
            row.update(channel=name, joint_status="refuted", observable=not i, actual=value, raw_value=value,
                       observation_reason="local_receipt_incomplete" if i else "observed",
                       raw_effect=None if i else False, status="unknown", agreement="unknown")
        return dict(effect_query_checks=self.rows, evidence=evidence), base, result

    def partial_votes(self, scenario):
        check, base, result = scenario
        return local_motion_votes(set(self.declared), self.declared, check, self.prediction, self.event, base, result)

    def residual(self):
        check, _, _ = self.partial()
        # Losing the last 3 merges the neighbouring 2 into a larger component.
        # The unrelated expansion of the 4s leaves exactly one unexplained pixel.
        base = dict(self.frame, frame=[[[1, 1, 0, 2, 3, 0, 4, 4, 0, 0]]])
        result = dict(self.frame, frame=[[[1, 1, 0, 2, 2, 0, 4, 4, 4, 0]]])
        context = dict(domain=dict(exclusions=[], include_displays=False), prototype=[[0, 0, 3]],
                       before_count=1, after_count=0)
        count = dict(family="count", context=context, values=[-1], changed=[[4, 0]],
                     before=[[4, 0, 3]], after=[])
        check["evidence"].update(complete=True, alternatives=[], public_delta={}, effects=[count],
                                 residual=[[8, 0]], live_meters=[], uncertain_meters=[])
        self.rows[0].update(actual=[0, 0], raw_value=[0, 0], raw_effect=True)
        for row in self.rows:
            row["joint_status"] = "unresolved"
        return check, base, result

    def test_complete_single_response_with_one_unexplained_pixel(self):
        scenario = self.residual()
        self.assertEqual(self.partial_votes(scenario), {"n": "unknown", "p": "unknown"})
        self.rows.reverse()
        self.assertEqual(self.partial_votes(scenario), {"n": "unknown", "p": "unknown"})

    def test_single_response_requires_original_coverage_and_its_own_stationary_sibling(self):
        for field, bad in (("residual", []), ("residual", [[4, 0]]), ("effects", []), ("complete", False),
                           ("alternatives", ["unresolved"]), ("action", dict(id=1))):
            scenario = self.residual()
            scenario[0]["evidence"][field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.partial_votes(scenario)
        scenario = self.residual()
        scenario[0]["evidence"]["effects"][0]["context"]["after_count"] = 1
        with self.assertRaisesRegex(ValueError, "Count coverage"):
            self.partial_votes(scenario)
        scenario = self.residual()
        self.rows[0].update(status="supported", agreement="supported")
        with self.assertRaisesRegex(ValueError, "partial motion evidence"):
            self.partial_votes(scenario)
        scenario = self.residual()
        self.rows[1].update(observable=True, actual=[0, 0], raw_value=[0, 0], raw_effect=True)
        with self.assertRaisesRegex(ValueError, "partial motion evidence"):
            self.partial_votes(scenario)

    def test_joint_counterexample_with_no_second_image(self):
        scenario = self.partial()
        self.assertEqual(self.partial_votes(scenario), {"n": "unknown", "p": "unknown"})
        self.rows.reverse()
        self.assertEqual(self.partial_votes(scenario), {"p": "unknown", "n": "unknown"})
        # Repeated qualifications of the same port never create a new missing member.
        self.declared["p"]["port"] = self.frozen["claim-p"]["port"] = 1
        with self.assertRaises(ValueError):
            self.partial_votes(scenario)

    def mixed(self):
        check, base, result = self.partial()
        motion, color = self.declared["n"], self.declared["p"]
        motion.update(value=[0, 1], definition_reads=["op"])
        color.update(operand=deepcopy(motion["operand"]), channel="pigment-0-0", value=2)
        for row in self.rows:
            q = self.declared[row["query_ref"]]
            self.frozen["claim-"+row["query_ref"]] = deepcopy(q)
            row.update(joint_status="unresolved", channel=q["channel"])
        self.rows[0]["raw_effect"] = True
        return check, base, result

    def test_moved_role_and_unobservable_color_do_not_confirm_each_other(self):
        scenario = self.mixed()
        check, base, result = scenario
        self.assertEqual(self.partial_votes(scenario), {"n": "unknown", "p": "unknown"})
        self.rows.reverse()
        self.assertEqual(self.partial_votes(scenario), {"n": "unknown", "p": "unknown"})
        payments = {r["query_ref"]: r for r in self.rows}
        with TemporaryDirectory() as folder:
            public = Path(folder)
            (public/"predictions").mkdir()
            (public/"predictions/c.json").write_text(json.dumps(self.prediction))
            blocked = dependent_motions(public, dict(self.event, command_ref="c"), check,
                                        list(self.declared.values()), payments, {"op"}, base, result)
            self.assertEqual(blocked, {"n"})
            self.assertIsNone(measured(self.declared["n"], payments["n"], check["evidence"]["effects"],
                                       base, result, deferred=blocked))

    def test_mixed_abstention_cannot_cover_a_stationary_color_or_a_recorded_reading(self):
        check, base, result = self.mixed()
        # An exact replacement component prevents treating the vacated
        # origin as background. No grant follows without its local verdict.
        exact = deepcopy(result)
        for frame in exact["frame"]:
            frame[0][:2] = [3, 3]
        self.assertFalse(self.partial_votes((check, base, exact)))
        check["evidence"]["effects"].append(dict(family="pigment", before=self.declared["p"]["operand"]))
        self.assertFalse(self.partial_votes((check, base, result)))

    def test_mixed_abstention_needs_its_own_port_and_joint_state(self):
        scenario = self.mixed()
        for field, value in (("actual", 0), ("raw_effect", True), ("joint_status", "refuted")):
            changed = deepcopy(scenario)
            changed[0]["effect_query_checks"][1][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.partial_votes(changed)
        for row in self.rows:
            row["joint_status"] = "refuted"
        self.assertFalse(self.partial_votes(scenario))
        self.declared["p"]["port"] = self.frozen["claim-p"]["port"] = 1
        with self.assertRaisesRegex(ValueError, "port changed binding"):
            self.partial_votes(scenario)

    def ambiguous(self):
        check, base, result = self.partial()
        # Two indistinguishable supports leave, and one new copy appears.
        result["frame"][-1][0] = [0, 0, 0, 0, 2, 0]
        check["evidence"]["public_delta"]["response_trace"][1]["changed_pixels"] = 3
        return check, base, result

    def returning_with_copy(self):
        # A unique sibling stays measurable. The second support disappears,
        # returns at the old location and has another copy at the end.
        check, base, result = self.partial()
        base["frame"][0][0][5] = 0
        result["frame"][0][0][3] = 0
        result["frame"][-1][0][3] = 2
        for transition, count in zip(check["evidence"]["public_delta"]["response_trace"], (6, 1), strict=True):
            transition["changed_pixels"] = count
        return check, base, result

    def test_reappearing_component_and_extra_copy_do_not_identify_a_departure(self):
        check, base, result = self.returning_with_copy()
        self.assertEqual(self.partial_votes((check, base, result)), {"n": "unknown", "p": "unknown"})
        # The same endpoints but an invalid intermediate frame cannot pay.
        broken = deepcopy(result)
        broken["frame"][0][0][3] = 2
        with self.assertRaises(ValueError):
            self.partial_votes((check, base, broken))
        # A new copy is not an observation of where the original went.
        self.rows[1].update(observable=True, observation_reason="observed", actual=[2, 0],
                            raw_value=[2, 0], raw_effect=False)
        with self.assertRaises(ValueError):
            self.partial_votes((check, base, result))

    def test_unchanged_origin_cannot_certify_a_logged_displacement_to_a_new_copy(self):
        check, base, result = self.returning_with_copy()
        check["evidence"]["effects"].append(dict(family="translation", before=[[3, 0, 2]], after=[[5, 0, 2]],
                                                 context=dict(unmatched_before=1, stationary=0),
                                                 changed=[[3, 0], [5, 0]], values=[2, 0]))
        with self.assertRaises(ValueError):
            self.partial_votes((check, base, result))

    def test_competing_sources_allow_no_member_credit(self):
        check, base, result = self.ambiguous()
        self.assertEqual(self.partial_votes((check, base, result)), {"n": "unknown", "p": "unknown"})
        self.declared["n"]["definition_reads"] = ["op"]
        event = dict(self.event, command_ref="c")
        payments = {r["query_ref"]: r for r in self.rows}
        with TemporaryDirectory() as folder:
            public = Path(folder)
            (public/"predictions").mkdir()
            (public/"predictions/c.json").write_text(json.dumps(self.prediction))
            blocked = dependent_motions(public, event, check, list(self.declared.values()), payments, {"op"}, base, result)
            self.assertEqual(blocked, {"n"})
            args = self.declared["n"], payments["n"], check["evidence"]["effects"], base, result
            with self.assertRaisesRegex(ValueError, "verdict"):
                measured(*args)
            self.assertIsNone(measured(*args, deferred=blocked))
            payments["n"].update(status="supported", agreement="supported")
            with self.assertRaisesRegex(ValueError, "abstention"):
                measured(*args, deferred=blocked)
            with self.assertRaisesRegex(ValueError, "partial motion"):
                dependent_motions(public, event, check, list(self.declared.values()), payments, {"op"}, base, result)

    def test_ambiguity_does_not_hide_a_logged_assignment(self):
        check, base, result = self.ambiguous()
        check["evidence"]["effects"].append(dict(family="translation", before=[[5, 0, 2]], after=[[4, 0, 2]],
                                                 changed=[[4, 0], [5, 0]], values=[-1, 0]))
        with self.assertRaises(ValueError):
            self.partial_votes((check, base, result))

    def test_filtered_or_foreign_sibling_gives_no_abstention(self):
        check, base, result = self.ambiguous()
        q = self.declared["n"]
        q["definition_reads"] = ["op"]
        payments = {r["query_ref"]: r for r in self.rows}
        for active in (set(), {"other"}, {"op"}):
            if active == {"op"}:
                payments["p"].update(context="elsewhere")
                self.declared["p"].update(context="elsewhere")
            self.assertFalse(dependent_motions(None, self.event, check, list(self.declared.values()),
                                               payments, active, base, result))

    def test_wrong_partial_motion_is_not_a_pending_answer(self):
        scenario = self.partial()
        for i, changes in ((0, dict(actual=[1, 0])), (0, dict(status="supported", agreement="supported")),
                           (0, dict(raw_effect=True)), (1, dict(status="refuted")),
                           (1, dict(raw_value=[0, 1])), (1, dict(observable=True)),
                           (1, dict(applicability="inapplicable")), (1, dict(event="foreign"))):
            check, before, result = deepcopy(scenario)
            check["effect_query_checks"][i].update(changes)
            with self.subTest(change=changes), self.assertRaises(ValueError):
                self.partial_votes((check, before, result))
        for field in ("event_ref", "before_ref", "action", "complete"):
            check, before, result = deepcopy(scenario)
            check["evidence"][field] = "changed"
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.partial_votes((check, before, result))
        for key in ("port", "context", "definition_version", "semantic_digest"):
            old = self.declared["p"][key]
            self.declared["p"][key] = "other"
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.partial_votes(scenario)
            self.declared["p"][key] = old
        for case in ("wrong_motion", "wrong_trace", "new_arrival", "lost_sibling", "duplicate"):
            check, before, result = deepcopy(scenario)
            if case == "wrong_motion":
                check["evidence"]["effects"][0]["values"] = [0, 2]
            if case == "wrong_trace":
                check["evidence"]["public_delta"]["response_trace"][0]["changed_pixels"] = 1
            if case == "new_arrival":
                result["frame"][-1][1][3] = 2
                check["evidence"]["public_delta"]["response_trace"][1]["changed_pixels"] = 2
            if case == "lost_sibling":
                check["effect_query_checks"].pop()
            if case == "duplicate":
                check["effect_query_checks"].append(check["effect_query_checks"][1])
            with self.subTest(case=case), self.assertRaises(ValueError):
                self.partial_votes((check, before, result))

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
