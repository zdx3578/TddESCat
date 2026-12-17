import unittest

from scripts.v19_count_demand_audit import (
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
        self.assertEqual(list(selected_attempts(decision).values()), [self.ledger])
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
