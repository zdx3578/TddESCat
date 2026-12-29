import unittest

from scripts.v19_count_demand_audit import (
    component_index, component_verdict, count_channel, inventory, probe_cost, verify_estimate, verify_wake,
    check_feedback, check_schedule, encoded, live_formulas, meter_extent,
    proof_key, selected_attempts, verify_calibration, verify_guard_set, verify_predictions, verify_reads, verify_receipt,
)
from tests.bench.v14_numeric_process import binding_read, components, digest


class CountDemandAuditTests(unittest.TestCase):
    def setUp(self):
        self.frame = [[5] * 15 for _ in range(10)]
        for y in (2, 3):
            self.frame[y][2:12] = [3] * 3 + [11] * 7
        box = dict(x=2, y=2, width=10, height=2)
        self.binding = dict(face=dict(box=box, fill=11, rim=5, source="first"),
                            blank=3, from_end=True, calibrated_at="changed")
        self.groups = components(self.frame)
        self.template = [[x, y, 3] for x in range(5) for y in range(2)]
        self.atom = dict(color=3, kind="component_color",
                         offsets=[[x, y] for x in range(3) for y in range(2)], position=[2, 2])
        self.branches = [[], [self.atom]]
        self.demand = dict(representative=digest([]), deferred=[digest([self.atom])], forms=2, guards=2,
                           scope=dict(absent=True, meter="a"*64), channel="count-"+"c"*64, terms=2,
                           hypotheses=2, separated=0)
        self.ledger = dict(demand=self.demand, version="mechanism-"+"d"*64, active=4,
                           withdrawn=0, dormant=0, protected=0, programs=1, aliases=3, attempted=4)

    def test_selected_attempt_and_lost_inventory(self):
        vote = dict(action=[1, -1, -1], attempts=[self.ledger], total=4, projection=dict(programs=1, aliases=3))
        decision = dict(action=dict(id=1), scalar_work=dict(competition=[vote]))
        self.assertEqual(list(selected_attempts(decision)[0].values()), [self.ledger])
        check_schedule(self.ledger, self.branches, 2, {digest([])})
        self.ledger["demand"] = dict(self.demand, representative=None, deferred=[])
        with self.assertRaisesRegex(ValueError, "undeclared"):
            check_schedule(self.ledger, self.branches, 2, {digest([])})
        with self.assertRaisesRegex(ValueError, "erased"):
            check_schedule(dict(self.ledger, attempted=8), self.branches, 2, {digest([])})
        del self.ledger["demand"]
        with self.assertRaisesRegex(ValueError, "inventory"):
            selected_attempts(decision)

    def test_distinct_guards_and_source_obligations(self):
        def run(demand, local, groups):
            return verify_guard_set(demand, self.branches, groups, ["prior"], local)
        key = digest([encoded(self.atom).decode()])
        self.assertEqual(run(self.demand, {key: ["prior"]}, self.groups), ["prior"])
        for deferred in ([], ["0" * 64], ["0" * 64] * 2):
            with self.assertRaises(ValueError):
                run(dict(self.demand, deferred=deferred), {}, self.groups)
        with self.assertRaisesRegex(ValueError, "different witnesses"):
            run(self.demand, {key: ["independent"]}, self.groups)
        self.frame[2][5] = 3
        with self.assertRaisesRegex(ValueError, "Unproved"):
            run(self.demand, {}, components(self.frame))

    def test_sources_belong_to_the_actual_dispatch_history(self):
        prior = {"e1": {"sequence": 1}, "e2": {"sequence": 2}}
        verify_reads(["e1", "e2"], {"e1"}, {"e1", "e2"}, prior)
        for rows, history in ((["e1"], prior), (["e1", "e1", "e2"], prior), (["e1", "e2"], {"e1": {}})):
            with self.assertRaisesRegex(ValueError, "evidence"):
                verify_reads(rows, {"e1"}, {"e2"}, history)

    def test_display_projection_rejects_duplicates_missing_and_external_matches(self):
        bindings = [self.binding]
        expected = binding_read(self.binding, self.frame)[0]
        self.assertEqual(meter_extent(self.template, bindings, self.frame, self.groups), expected)
        self.assertIsNone(meter_extent(self.template, bindings * 2, self.frame, self.groups))
        self.assertIsNone(meter_extent(self.template[:6], bindings, self.frame, self.groups))
        self.frame[1][2] = 8
        self.assertIsNone(meter_extent(self.template, bindings, self.frame, components(self.frame)))
        self.frame[1][2] = 5
        for y in (6, 7):
            self.frame[y][6:11] = [3] * 5
        self.assertIsNone(meter_extent(self.template, bindings, self.frame, components(self.frame)))

    def test_origin_and_direction_need_prior_calibration(self):
        first = [row[:] for row in self.frame]
        for y in (2, 3):
            first[y][2:12] = [11] * 10
        packets = dict(first=dict(frame=[first]), changed=dict(frame=[self.frame]))
        history = dict(first=dict(response_blob="first", sequence=1),
                       changed=dict(response_blob="changed", sequence=2, before_ref="first", action=dict(id=1)))
        verify_calibration(self.binding, dict(sequence=3), history, packets.__getitem__)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            verify_calibration(dict(self.binding, from_end=False), dict(sequence=3), history, packets.__getitem__)
        with self.assertRaisesRegex(ValueError, "Unconfirmed"):
            verify_calibration(self.binding, dict(sequence=2), history, packets.__getitem__)

    def test_formula_and_scope_are_publicly_readable(self):
        key = "component-count/color/5"
        features = {"command": 1, "value": 0, "role-members": 0, key: 1}
        palette = {f"component-count/color/{c}": 1 for c in (3, 5, 11)}
        scope = dict(family="count", unit="discrete-component", capacity=None, before=0,
                     instance=digest(["all-visible-component-count", self.template]),
                     source=dict(visibility=[], template=self.template, include_displays=True, exclusions=[]),
                     meters=[], state=dict(features=features | palette, slots=palette))
        term = dict(code="0", ports=[], guard=[[key, 1]])

        def run(image):
            return verify_predictions(scope, dict(basis=0), [image], self.frame, self.groups, dict(id=1), None)

        self.assertEqual(run((term, 0, True)), scope["state"])
        for image in ((term, 1, True), (term, 0, False), (dict(term, ports=[key]), 0, True),
                      (dict(term, guard=[["missing", 0]]), 0, True), (dict(term, ports=["missing"]), 0, True)):
            with self.assertRaisesRegex(ValueError, "counterexample"):
                run(image)

    def test_only_verified_numeric_roles_sleep(self):
        scope = dict(meters=[self.binding], language={"r": dict(template=self.template)})
        args = scope, dict(slots=dict(r=0)), self.frame, self.groups
        ordinary = (dict(ports=[]), 0, True)
        old = (dict(ports=["", "r"]), 0, True)
        open_role = (dict(ports=["r", "unknown"]), 0, True)
        self.assertEqual(live_formulas([ordinary, old, open_role], *args), [ordinary, open_role])
        self.assertEqual(live_formulas([old], *args), [old])

    def test_hidden_protected_identity_uses_its_own_history_and_semantics(self):
        ticket = dict(context="prior", operand=dict(count=0), semantic_digest="meaning")
        term = dict(code="0", ports=[""], guard=[])
        key, qualification = proof_key("rule", "count", self.branches[1], term, "total", ticket, ["d", 2])
        args = "rule", "count", self.branches, [(term, 0, True)], ticket
        check_feedback(*args, ["d", 3], {key: [qualification]})
        with self.assertRaisesRegex(ValueError, "protected"):
            check_feedback(*args, ["d", 2], {key: [qualification]})

    def test_real_refutation_and_unknown_boundary_are_distinct(self):
        q = dict(query_ref="q", definition="d", definition_version="v", qualification="a",
                 semantic_digest="digest", context="c", channel="count")
        event = dict(event_id="action")
        receipt = dict(q, event="action", observable=True, raw_value=1, raw_effect=False, agreement="refuted")
        self.assertEqual(verify_receipt(q, receipt, event, 1, True), "refuted")
        for bad in (dict(receipt, agreement="supported"), dict(receipt, query_ref="other")):
            with self.assertRaises(ValueError):
                verify_receipt(q, bad, event, 1, True)
        with self.assertRaises(ValueError):
            verify_receipt(q, receipt, event, 1, False)
        unknown = dict(receipt, observable=False, raw_value=None, raw_effect=None, agreement="unknown")
        self.assertEqual(verify_receipt(q, unknown, event, 1, False), "unknown")

    def test_unreadable_receipt_rejects_false_like_and_inapplicable_fields(self):
        q = dict(query_ref="q", definition="d", definition_version="v", qualification="a",
                 semantic_digest="digest", context="c", channel="count")
        receipt = dict(q, event="action", observable=False, raw_value=None, raw_effect=None,
                       actual=None, agreement="unknown", status="unknown")
        for field, fake in (("observable", 0), ("agreement", "not_applicable"), ("raw_value", 0),
                            ("raw_effect", False), ("actual", 1), ("status", "supported")):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "unreadable"):
                verify_receipt(q, dict(receipt, **{field: fake}), dict(event_id="action"), None, False)

    def test_preflight_cannot_vanish_in_whole_or_part(self):
        session = dict(count_branch_demand_version=1, count_guard_plan_version=1, meter_activation_version=3)
        vote = dict(action=[1, -1, -1], attempts=[self.ledger], total=4, projection=dict(programs=1, aliases=3))
        decision = dict(action=dict(id=1), scalar_work=dict(competition=[vote]), **session)
        with self.assertRaisesRegex(ValueError, "forecast"):
            selected_attempts(decision, session=session)
        with self.assertRaisesRegex(ValueError, "protocol"):
            selected_attempts(dict(decision, count_guard_plan_version=0), session=session)
        self.demand.update(generation_ns=8, forecast=dict(raw=8, attempted=4, probes=1, physical=1, preparation_ns=1))
        selected_attempts(decision, session=session)
        del self.demand["generation_ns"]
        with self.assertRaises(ValueError):
            selected_attempts(decision, session=session)

    def test_relation_forecast_and_first_visit_cost_are_distinct(self):
        self.demand.update(deferred=[], representative=None, separated=None, generation_ns=5,
                           forecast=dict(raw=None, attempted=None, probes=0, physical=0, preparation_ns=2))
        verify_estimate(self.ledger, True, 0, 0)
        with self.assertRaisesRegex(ValueError, "missing"):
            verify_estimate(self.ledger, False, 0, 0)
        self.demand["forecast"].update(raw=8, attempted=8, probes=1, physical=0)
        with self.assertRaisesRegex(ValueError, "unvisited"):
            verify_estimate(dict(self.ledger, attempted=8), False, 1, 1)

    def test_wrapped_component_cannot_borrow_a_plain_or_other_candidate_probe(self):
        one = dict(kind="effect_port", port=1, predicate=self.atom)
        other = dict(one, port=2)
        seen = set()
        self.assertEqual(probe_cost(self.branches, seen), (1, 1))
        self.assertEqual(probe_cost([[], [self.atom], [one]], seen), (2, 1))
        self.assertEqual(probe_cost([[], [one], [other], [other]], seen), (3, 2))
        self.assertEqual(probe_cost(self.branches, set()), (1, 1))
        cells = component_index(self.groups)
        self.assertEqual(component_verdict(one, cells), "proven")
        self.assertEqual(component_verdict(other, cells), "unknown_truth")
        self.assertEqual(component_verdict(dict(self.atom, color=7), cells), "disproven")
        self.assertEqual(component_verdict(dict(self.atom, offsets=[[0, 0]]), cells), "unknown_truth")

    def test_channel_multiplicity_counts_every_model_before_filtering(self):
        channel = count_channel(self.template, [], True)
        other = count_channel(self.template, [self.binding], False)
        self.assertNotEqual(channel, other)
        active = [("live", 1, [channel], "bound"), ("multi", 1, [channel, None], "partial")]
        observed = [("live", 1, [channel], "shadow"), ("retired", 1, [channel], "no active claims"),
                    ("other", 3, [channel], "other action")]
        models, counts = inventory(active, observed)
        self.assertEqual(counts[1, channel], 3)
        self.assertEqual(counts[3, channel], 1)
        self.assertEqual([v for _, v in models[1]], ["bound", "partial", "no active claims"])

    def test_reopened_unknown_total_must_be_present_and_unresolved(self):
        cells = component_index(self.groups)
        branches = [[], [dict(self.atom, offsets=[[0, 0]])]]
        present = {digest(b) for b in branches}
        rows = [dict(predicate=digest(b), semantics=["symbol", semantic], guard=truth, holds=value, value=0)
                for b, truth, value in zip(branches, ("proven", "unknown_truth"), (True, None))
                for semantic in ("sufficient", "total")]
        self.assertEqual(verify_wake(self.ledger, branches, cells, rows, present)["unknown_truth"], 2)
        for fake in (rows[:-1], rows[:-1] + [rows[-2]], rows[:-1] + [dict(rows[-1], holds=True)]):
            with self.assertRaises(ValueError):
                verify_wake(self.ledger, branches, cells, fake, present)

    def test_meter_occlusion_preserves_visible_disagreement_and_unknown(self):
        from scripts.v19_count_demand_audit import count_frame_gap

        action = dict(id=2)
        event = dict(action=action, event_id="after", before_ref="before")
        hidden = [[0]*15 for _ in range(10)]
        key = binding_read(self.binding, self.frame)[0]
        scope = dict(family="count", source=dict(exclusions=[self.binding], include_displays=False),
                     meters=[self.binding])
        trace = [dict(response_frame=i, changed_pixels=150) for i in (0, 1)]
        delta = dict(response_trace=trace, unresolved_meter_windows=[[2, 2, 10, 2]])
        evidence = dict(action=action, event_ref="after", before_ref="before", complete=False,
                        residual=[], effects=[], frames=[0, 1], public_delta=delta,
                        uncertain_meters=[key], live_meters=[self.binding],
                        alternatives=["measurement_visibility_unresolved",
                                      "intermediate_frames_require_separate_interpretation"])

        def prove(ev=evidence, frames=None, source=scope):
            return count_frame_gap(source, event, ev, self.frame, frames or [hidden, self.frame])

        gap = prove()
        self.assertEqual(gap, dict(changed=[150, 150], unreadable={key: [0]}))
        for ev in (dict(evidence, complete=True), dict(evidence, residual=[[0, 1]]),
                   dict(evidence, effects=[dict(family="count")])):
            self.assertIsNone(prove(ev))
        self.assertIsNone(prove(frames=[self.frame, hidden]))
        for change in (dict(uncertain_meters=[]), dict(alternatives=[]), dict(live_meters=[]), dict(event_ref="other"),
                       dict(public_delta=dict(delta, response_trace=trace[:1])),
                       dict(public_delta=dict(delta, unresolved_meter_windows=[[2, 2, 5, 2]]))):
            with self.assertRaises(ValueError):
                prove(dict(evidence, **change))
        q = dict(query_ref="q", definition="d", definition_version="v", qualification="a",
                 semantic_digest="digest", context="c", channel="count", holds=True, guard="proven",
                 window="final", phase=-1, semantics="sufficient", value=0)
        receipt = dict(q, event="after", observable=False, independent=True, raw_value=None, raw_effect=None,
                       observation_reason="local_receipt_incomplete", joint_status="unresolved", actual=None,
                       applicability="applicable", agreement="unknown", status="unknown")
        self.assertEqual(verify_receipt(q, receipt, event, 1, True, gap=gap, scope=scope), "unknown")
        with self.assertRaises(ValueError):
            verify_receipt(q, receipt, event, 1, True)
        for change in (dict(raw_value=1), dict(joint_status="refuted"), dict(status="supported"),
                       dict(independent=False), dict(window="intermediate"), dict(phase=0),
                       dict(observation_reason="unbound_role")):
            with self.assertRaises(ValueError):
                verify_receipt(q, dict(receipt, **change), event, 1, True, gap=gap, scope=scope)

    def test_incomplete_count_with_motion_replays_every_residual_and_phase(self):
        from copy import deepcopy
        from scripts.v19_count_demand_audit import count_frame_gap

        # A split and a merge relocate the two-cell shape without changing
        # the pigment of any of its source or destination pixels.
        self.frame[7][1:4] = [9] * 3
        self.frame[7][9:11] = [9] * 2
        middle = deepcopy(self.frame)
        middle[7][3] = 5
        after = deepcopy(middle)
        after[7][7:9] = [9, 9]
        action = dict(id=2)
        event = dict(action=action, event_id="after", before_ref="before")
        scope = dict(family="count", source=dict(exclusions=[self.binding], include_displays=False),
                     meters=[self.binding])
        effect = dict(family="translation", before=[[9, 7, 9], [10, 7, 9]], after=[[1, 7, 9], [2, 7, 9]],
                      changed=[], values=[-8, 0], context=dict(unmatched_before=1, stationary=0))
        key = digest(["translation", None, effect["before"], effect["after"], effect["values"]])
        phases = [dict(query=key, values=[None, [-8, 0]])]
        delta = dict(response_trace=[dict(response_frame=i, changed_pixels=i+1) for i in (0, 1)], phase_outputs=phases)
        residual = [[3, 7], [7, 7], [8, 7]]
        evidence = dict(action=action, event_ref="after", before_ref="before", complete=False,
                        residual=residual, effects=[effect], frames=[0, 1], public_delta=delta,
                        uncertain_meters=[], live_meters=[self.binding],
                        alternatives=["intermediate_frames_require_separate_interpretation"])

        def prove(**edits):
            return count_frame_gap(scope, event, dict(evidence, **edits), self.frame, [middle, after])

        gap = prove()
        self.assertEqual(gap, dict(changed=[1, 2], unreadable={}, residual=residual, translations=1))
        self.assertIsNone(prove(effects=[]))
        for edit in (dict(residual=[]), dict(residual=residual[1:]), dict(effects=[effect, effect]),
                     dict(effects=[dict(effect, changed=[[9, 7]])]), dict(effects=[dict(effect, values=[-7, 0])]),
                     dict(public_delta=dict(delta, phase_outputs=[dict(query=key, values=[[0, 0], [-8, 0]])])),
                     dict(public_delta=dict(delta, phase_outputs=phases*2)), dict(live_meters=[])):
            with self.assertRaises(ValueError):
                prove(**edit)
        q = dict(query_ref="q", definition="d", definition_version="v", qualification="a",
                 semantic_digest="digest", context="c", channel="count", holds=True, guard="proven",
                 window="final", phase=-1, semantics="sufficient", value=0)
        receipt = dict(q, event="after", observable=False, independent=True, raw_value=None, raw_effect=None,
                       observation_reason="local_receipt_incomplete", joint_status="unresolved", actual=None,
                       applicability="applicable", agreement="unknown", status="unknown")
        self.assertEqual(verify_receipt(q, receipt, event, 0, True, gap=gap, scope=scope), "unknown")
        with self.assertRaises(ValueError):
            verify_receipt(q, receipt, event, 1, True, gap=gap, scope=scope)
