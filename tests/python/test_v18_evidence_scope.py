"""Predicate truth tables only, without registering a launch or constructing game inputs."""

from itertools import product
from unittest import TestCase

from scripts.v18_capability_evidence import launch_scope, method_use_status, progress_state


class EvidenceScope(TestCase):
    def test_launch_conditions_are_conjunctive(self):
        flags = ("stable", "complete", "official", "replayed", "same_build", "same_profile")
        for values in product((True, False), repeat=len(flags)):
            kwargs = dict(zip(flags, values, strict=True))
            for seal in ("verified", "unsealed_origin", "missing_private_origin", "unverified_commit"):
                for a, b in (("a", "a"), ("b", "a"), (None, None)):
                    self.assertEqual(launch_scope(seal, a, b, **kwargs) == "verified",
                                     all(values) and seal == "verified" and a == b == "a")

    def test_no_measurement_and_mixed_outcomes(self):
        def state(**counts):
            return progress_state(counts, active=True, checked=True, waiting=False)
        self.assertEqual(state(), "no_observed_opportunity")
        self.assertEqual(progress_state({}, active=False, checked=True, waiting=False), "not_recorded")
        self.assertEqual(progress_state({}, active=True, checked=False, waiting=True), "no_checked_actions")
        self.assertEqual(progress_state({}, active=True, checked=True, waiting=True), "pending")
        self.assertEqual(state(same_source=3, unread=1), "insufficient_evidence")
        self.assertEqual(state(not_selected=3), "not_selected")
        self.assertEqual(state(supported=7, refuted=1), "mixed")
        self.assertEqual(state(mixed_predictions=1, supported=3), "mixed")
        self.assertEqual(state(accompanying=1), "observed")
        self.assertEqual(state(history_projection_refuted=3, history_projection_training_group=1), "refuted")
        self.assertEqual(state(history_projection_supported=1), "supported")
        self.assertEqual(state(different_ordered_endpoint=5), "observed")
        self.assertEqual(state(effect_prepared=4, effect_repeated=1), "observed")

    def test_reading_a_retired_method_cannot_restore_search_credit(self):
        for stage, witnessed, retired, verdict in product(
                ("single", "joint", "recheck"), (True, False), (True, False), ("supported", "refuted", None)):
            reading = dict(stage=stage)
            if verdict:
                reading["verdict"] = verdict
            observed = method_use_status(reading, dict(status="witnessed" if witnessed else "unproven"), retired)
            self.assertEqual(observed == "supported",
                             verdict == "supported" and stage != "recheck" and witnessed and not retired)
            self.assertEqual(observed == "refuted", verdict == "refuted")

    def test_domain_denominators_do_not_pool_different_menus(self):
        from scripts.v18_capability_evidence import MenuOpportunities

        counter = MenuOpportunities()
        self.assertEqual(counter.report(), [])
        for a, phases in (((6, 0, 1), [None]), ((6, 0, 1), [0, 1]), ((1, -1, -1), [0])):
            counter.add([6, 1], a, phases)
        counter.add([6], (6, 63, 63), None)
        joined, separate = counter.report()
        ordinary, click = joined["by_action"]
        self.assertEqual((ordinary["opportunity_adoption"], ordinary["parameter_coverage"]), (1/3, 1))
        self.assertEqual((click["dispatched"], click["distinct_commands"]), (2, 1))
        self.assertEqual((click["opportunity_adoption"], click["parameter_coverage"]), (2/12288, 1/4096))
        self.assertEqual(click["measured"], dict(observed=2, readable=1, changed=1, complete=1))
        self.assertEqual(separate["by_action"][0]["unmeasured_phases"], 1)
        for a in ((6, 64, 0), (6, -1, 3), (1, 0, 0), (3, -1, -1)):
            with self.assertRaises(ValueError):
                counter.add([1, 6], a, None)
        self.assertEqual(counter.report(), [joined, separate])

    def test_joint_refresh_requires_a_shared_proof_not_just_two_true_columns(self):
        from scripts.v14_public_validation import EffectDependencyAudit
        from scripts.v14_effect_alternatives import surviving_effect_basis

        def proof(source, n):
            return dict(status="supported", event=n, joint=True, control_validation=dict(event=source))

        def column(i):
            return dict(definition=i, qualification=i)
        for a, b, c, tracking in product((1, 2), (1, 2), (1, 2), (True, False)):
            audit = EffectDependencyAudit(track_joint=tracking)
            for i, s in enumerate([a, b, c]):
                audit.record((i, i), proof(s, 3), True, {})
            changed = {}
            audit.watches[(0, 0)].add("port")
            audit.record((0, 0), proof(b, 4), True, changed)
            self.assertEqual(bool(changed), tracking and a != b)
            ports = [[column(0), column(1)], [column(2)]]
            basis = dict(ports=ports, version=1, joint=True)
            def witness(w):
                i = w["definition"]
                return dict(query=i, event=audit.feedback[i, i]["control_validation"]["event"]), True
            for lane in [1, 2]:
                origin = dict(control_bases=[basis], control_lane=lane)
                live, checked = surviving_effect_basis(origin, audit.feedback, witness)
                self.assertTrue(checked)
                self.assertEqual(live is not None, b == c)
                audit.feedback[0, 0] = proof(a, 3)
                live, _ = surviving_effect_basis(origin, audit.feedback, witness)
                self.assertEqual(live is not None, c in (a, b))
                audit.feedback[0, 0] = proof(b, 4)


class SharedDistinctionProofs(TestCase):
    def test_nonempty_cover_and_every_private_witness(self):
        from scripts.v14_public_validation import minimal_distinction_cover, semantic_digest
        from scripts.v18_capability_evidence import checked_cover_use

        columns = [[], [1], [2], [1, 2], [2, 3], [1, 3]]
        for first, second in product(columns, repeat=2):
            cover = minimal_distinction_cover([first, second], [[1, 2], [1, 3]])
            if not first or not second:
                with self.assertRaises(ValueError):
                    checked_cover_use(cover)
                continue
            result = checked_cover_use(cover)
            self.assertEqual(result["proof"], semantic_digest(cover))
            self.assertEqual(result["requirements"], 2)
            self.assertEqual(len(result["deletion"]), len(cover["selected"]))
            for bad in (dict(cover, deletion=[]), dict(cover, selected=[]), dict(cover, unresolved=[1])):
                with self.assertRaises(ValueError):
                    checked_cover_use(bad)
        with self.assertRaises(ValueError):
            checked_cover_use(minimal_distinction_cover([], []))

    def test_absent_version_does_not_inherit_a_new_contract(self):
        from scripts.v18_capability_evidence import DistinctionUses
        from tests.bench.v14_program_process import Evidence

        for invalid in (False, True, -1, 2, "1"):
            with self.assertRaises(ValueError):
                DistinctionUses(invalid)
        old = DistinctionUses(0).report(Evidence())
        self.assertTrue(all(r["state"] == "not_recorded" for r in old["domains"].values()))
        self.assertEqual(DistinctionUses(1).report(None)["domains"]["computation"]["state"], "not_measured")
        empty = DistinctionUses(1).report(Evidence())
        self.assertFalse(empty["observed_in_all_domains"])
        self.assertTrue(all(r["state"] == "no_verified_use" for r in empty["domains"].values()))

    def test_duplicate_ports_require_unanimous_measurements(self):
        from scripts.v18_capability_evidence import dispatch_statuses

        for a, b in product(("supported", "refuted", "unread"), repeat=2):
            rows = [(1, a), (None, a), (1, b), (2, "refuted"), (3, "unread")]
            expected = {2: "refuted"}
            if a == b and a != "unread":
                expected[1] = a
            self.assertEqual(dispatch_statuses(rows), expected)
            self.assertEqual(dispatch_statuses(reversed(rows)), expected)
