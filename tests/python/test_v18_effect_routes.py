"""Finite visible policy graphs and dependency sets, without environment fixtures."""

from copy import deepcopy
import unittest

from scripts.v14_control_qualification import checked_public_branches
from scripts.v14_public_validation import EffectPreparationAudit
from scripts.v18_effect_route import (
    check_binding_change, checked_live_route, checked_routes, operation_and_action, qualification_change,
    route_branch, route_plan, route_reads,
)
from scripts.v14_public_windows import experimental_use_counts
from tests.bench.v14_computation_process import canonical


def visible(state):
    return {key: state[key] for key in ("frame", "shape", "actions")}


def context(state):
    return canonical([0, state["shape"], state["frame"], state["actions"]])


class ExperimentalRouteTest(unittest.TestCase):
    def setUp(self):
        # Producer A reaches the demonstrated input T or either hidden state
        # behind S. Both S states must have a common next command to T.
        self.views = {s: dict(id=s, frame=label, actions=[1, 2, 3], shape=[1, 1], history=[])
                      for s, label in enumerate(("R", "T", "S", "S"), 1)}
        self.condition = dict(producer=dict(id=1), consumer=dict(id=2),
                              origin=context(self.views[1]), prepared=context(self.views[2]))
        self.bindings, self.transitions, enabled, versions = [], [], [], {}
        for state, command, targets in ((1, 1, [2, 3, 4]), (3, 3, [2]), (4, 3, [2])):
            action = [command, -1, -1]
            enabled.append(dict(state=state, actions=[action]))
            rule = "rule" + str(state)
            versions[rule] = "v"
            edges = [dict(target=t, rule=rule, expected={}, control_proofs=[], receipt_successor=None)
                     for t in targets]
            receipts = [dict(rule=rule, reads=["support" + str(t)]) for t in targets]
            self.bindings.append(dict(state=state, action=action, edges=edges, receipts=receipts,
                                      candidates=[dict(rule=rule, mechanism="v", expected={})], unresolved=[], refuted=[]))
            self.transitions.append(dict(state=state, action=action, successors=targets, reads=[rule],
                                         domain="proven", complete=True, failed=False))
        enabled.append(dict(state=2, actions=[]))
        self.proof = dict(states=list(self.views), goal=[2], belief=[1], versions=versions, max_work=5,
                          enabled=enabled, transitions=self.transitions,
                          observations=[dict(state=s, labels=[canonical(visible(v))]) for s, v in self.views.items()],
                          projected_inputs=dict(views=list(self.views.values()), bindings=self.bindings, frontier=[]))

    def plan(self, remaining=3):
        return route_plan(self.proof, self.condition, remaining)

    def test_route_and_preparations_follow_the_current_level(self):
        def key(view):
            return canonical([3, view["shape"], view["frame"], view["actions"]])

        condition = dict(self.condition, origin=key(self.views[1]), prepared=key(self.views[2]))
        reason, steps = route_plan(self.proof, condition, 3, level=3)
        self.assertIsNone(reason)
        checked_public_branches(steps, condition["consumer"], 3, 2)
        with self.assertRaises(ValueError):
            route_plan(self.proof, condition, 3, level=2)
        prior = dict(game_id="test", guid="s", state="NOT_FINISHED", levels_completed=3,
                     frame=[[[0]]], available_actions=[1, 7])
        event = dict(action=dict(id=1), event_id="e", before_ref="r")
        audit = EffectPreparationAudit(dict(execution={}), version=5)
        audit.observe(event, prior, prior, "origin")
        self.assertEqual(len(audit.rows), 1)
        audit.observe(dict(event, action=dict(id=7)), prior, prior, "origin")
        self.assertFalse(audit.rows)
        audit.observe(event, prior, dict(prior, levels_completed=4), "origin")
        self.assertFalse(audit.rows)
        old = EffectPreparationAudit(dict(execution={}), version=4)
        old.observe(event, prior, prior, "origin")
        self.assertFalse(old.rows)

    def test_only_public_output_selects_the_exact_suffix(self):
        reason, steps = self.plan()
        self.assertIsNone(reason)
        checked_public_branches(steps, self.condition["consumer"], 0, 2)
        self.assertEqual([s["before"] for s in steps], [1, 1, 1, 3, 4])
        self.assertEqual(route_branch(steps, visible(self.views[2])), [])
        self.assertIsNone(route_branch(steps, visible(self.views[1])))
        subset = route_branch(steps, visible(self.views[3]))
        self.assertEqual([s["before"] for s in subset], [3, 4])
        self.assertTrue(all(s["belief"] == [3, 4] for s in subset))
        self.assertEqual(route_branch(subset, visible(self.views[2])), [])
        changed = deepcopy(steps)
        changed[2]["next_command"] = None
        with self.assertRaises(ValueError):
            route_branch(changed, visible(self.views[3]))
        with self.assertRaises(ValueError):
            route_branch(steps[:3], visible(self.views[3]))

    def test_dependency_loss_respects_the_live_suffix(self):
        _, steps = self.plan()
        remaining = route_branch(steps, visible(self.views[3]))
        cap = dict(route=dict(steps=remaining))
        current = [dict(rule="rule3", mechanism="v"), dict(rule="replacement", mechanism="v2")]

        def check(change, rows):
            rejected = dict(reason="dependency_changed", change=change)
            checked_live_route(cap, self.proof, rejected, {(3, -1, -1): rows}, None, None,
                               history_version=None, receipt=None, visits=None, ledger=None,
                               decision_at=None, receipt_checker=None, refutations=None)

        lost = dict(source="rule4", version="v", current=None)
        # An independently admitted replacement does not revive rule4.
        check(lost, current)
        for damage in (dict(source="rule1"), dict(source="rule3"), dict(version="old"), dict(current="v")):
            with self.assertRaisesRegex(ValueError, "matching changed dependency"):
                check(dict(lost, **damage), current)
        with self.assertRaisesRegex(ValueError, "matching changed dependency"):
            check(lost, [*current, dict(rule="rule4", mechanism="v")])

    def test_bound_reserves_the_final_experiment_and_includes_every_rival(self):
        self.assertEqual(self.plan(2), ("insufficient_budget", []))
        self.transitions[2]["failed"] = True
        self.assertEqual(self.plan(), ("no_common_route", []))
        self.transitions[0]["complete"] = False
        self.assertEqual(self.plan(), ("incomplete_root", []))

    def test_factorized_roots_retain_the_unsplit_support_and_use_numeric_trace_order(self):
        # planning_wire sorts state identifiers by repr. projected_trace uses numbers.
        self.proof["belief"] = [10, 5, 6]
        inputs = self.proof["projected_inputs"]
        for i, state in enumerate((5, 6, 10)):
            self.proof["states"].append(state)
            inputs["views"].append(dict(self.views[1], id=state))
            self.proof["observations"].append(dict(self.proof["observations"][0], state=state))
            self.proof["enabled"].append(dict(self.proof["enabled"][0], state=state))
            edge = self.bindings[0]["edges"][i]
            self.bindings.append(dict(self.bindings[0], state=state, binding=edge["rule"], edges=[edge]))
            self.transitions.append(dict(self.transitions[0], state=state, successors=[edge["target"]]))
        reason, steps = self.plan()
        self.assertIsNone(reason)
        self.assertEqual([s["before"] for s in steps[:3]], [5, 6, 10])
        for s in steps[:3]:
            self.assertEqual(s["belief"], [5, 6, 10])
            self.assertEqual(s["support_reads"], ["support2", "support3", "support4"])
        self.bindings[-1]["receipts"] = []
        with self.assertRaises(ValueError):
            self.plan()

    def test_denial_retains_the_simple_offer_and_does_not_count_as_adoption(self):
        self.transitions[2]["failed"] = True
        digest = canonical(self.proof)
        goal = dict(definition="experiment", condition=self.condition, reads=[])
        offers = {"experiment": dict(goal=goal, previous=None)}
        denial = dict(definition="experiment", previous=None, proof=digest, reason="no_common_route")
        arb = dict(candidates=[], planning_proofs={digest: self.proof}, effect_route_rejections=[denial])
        decision = dict(task_arbitration=arb, candidates=[dict(action=self.condition["producer"],
                                                              projected_sources=self.bindings[0]["candidates"])])
        def compare():
            return checked_routes(offers, None, decision, dict(command_ref="root"), 3, {}, None, {})

        self.assertEqual(compare(), {})
        self.assertNotIn("route", offers["experiment"])
        summary = experimental_use_counts([dict(audit=dict(effect_preparation=dict(
            offered=list(offers), selected=None, route_rejections=[denial])))])
        self.assertEqual(summary["selected"], 0)
        self.assertEqual(summary["effect_routes"], dict(offered=0, declined={"no_common_route": 1}))
        denial["reason"] = "incomplete_root"
        with self.assertRaises(ValueError):
            compare()
        arb["effect_route_rejections"] = []
        with self.assertRaises(ValueError):
            compare()

    def test_a_split_must_include_the_demonstrated_outcome(self):
        self.transitions[0]["successors"] = [3, 4]
        del self.bindings[0]["edges"][0]
        del self.bindings[0]["receipts"][0]
        self.assertEqual(self.plan(), ("unsplit_root", []))
        self.views[4]["frame"] = "X"
        self.proof["observations"][3]["labels"] = [canonical(visible(self.views[4]))]
        self.assertEqual(self.plan(), ("missing_demonstration", []))

    def test_root_goal_work_and_versions_are_derived(self):
        for key, value in (("max_work", 4), ("goal", [2, 3]), ("goal", [])):
            with self.assertRaises(ValueError):
                route_plan(dict(self.proof, **{key: value}), self.condition, 3)
        self.bindings[1]["edges"][0]["control_proofs"] = [dict(definition_version="old")]
        with self.assertRaises(ValueError):
            self.plan()

    def test_role_of_each_command_and_source_order(self):
        _, steps = self.plan()
        cap = dict(goal=dict(condition=self.condition, reads=["origin", "support2"]), previous=None)
        self.assertEqual(operation_and_action(cap), ("prepare_observed_effect", dict(id=1)))
        cap["route"] = dict(confirmed=[], steps=steps)
        self.assertEqual(operation_and_action(cap), ("route_observed_effect", dict(id=1)))
        cap["previous"] = "p"
        cap["route"].update(confirmed=["p"], steps=steps[3:])
        self.assertEqual(operation_and_action(cap), ("route_observed_effect", dict(id=3)))
        steps[3]["control_proofs"] = [dict(control_validation=dict(event="v"))]
        steps[3]["receipt_successor"] = dict(partition=[dict(sources=[dict(before=x, event=y)])
                                                      for x, y in (("v", "a"), ("a", "b"))])
        self.assertEqual(route_reads(cap), ["origin", "support2", "p", "v", "a", "b"])
        cap["live"] = dict(outcomes=[dict(support_reads=["a", "live"], review_reads=["review"],
                                          receipt_successor=dict(sources=[dict(before="v", event="new")]))],
                           census=dict(refuted=[dict(event="disproof")]))
        self.assertEqual(route_reads(cap), ["origin", "support2", "p", "v", "a", "b", "live", "review",
                                            "new", "disproof"])
        del cap["live"]
        cap["route"].update(confirmed=["p", "q"], steps=[])
        self.assertEqual(operation_and_action(cap), ("test_prepared_effect", dict(id=2)))
        self.assertEqual(route_reads(cap), ["origin", "support2", "p", "q"])

    def test_no_fictitious_rejection_or_stale_support(self):
        _, steps = self.plan()
        heads = steps[3:]
        ranking = [c for binding in self.bindings[1:] for c in binding["candidates"]]
        change = dict(census=dict(candidates=ranking, unresolved=[], refuted=[]),
                      outcomes=[dict(visible(self.views[2]), rule=s["rule"], expected={},
                                     control_proofs=[], receipt_successor=None) for s in heads])
        for reason in ("frame_patch_changed", "live_successor_unproved"):
            with self.assertRaises(ValueError):
                check_binding_change(reason, change, ranking, heads, None)
        check_binding_change(None, change, ranking, heads, None)
        rival = dict(rule="rival", mechanism="new", expected={})
        ranking.append(rival)
        with self.assertRaises(ValueError):
            check_binding_change(None, change, ranking, heads, None)
        change["census"]["refuted"].append(dict(rule="rival", mechanism="new", event="e"))
        check_binding_change(None, change, ranking, heads, None)
        change["outcomes"][0]["frame"] = "changed"
        check_binding_change("frame_patch_changed", change, ranking, heads, None)
        with self.assertRaises(ValueError):
            check_binding_change(None, change, ranking, heads, None)
        support = dict(event="validation", sequence=1)
        heads[0]["control_proofs"] = [dict(definition="d", qualification="q", control_validation=support,
                                           output_reads=[dict(definition="input", scope="x")])]
        ledger = {("d", "q"): dict(status="supported", control_validation=support)}
        self.assertIsNone(qualification_change(heads, ledger))
        ledger["input", "x"] = dict(event="loss", query="query", sequence=2)
        self.assertEqual(qualification_change(heads, ledger)["refutations"][0]["event"], "loss")

    def test_protocol_versions_are_not_coerced(self):
        config = dict(execution=dict(max_public_commands=8))
        for v in (1, 2, 3, 4, 5):
            self.assertEqual(EffectPreparationAudit(config, version=v).version, v)
        for bad in (None, False, 3.0, 4.0, 5.0, 6):
            with self.assertRaises(ValueError):
                EffectPreparationAudit(config, version=bad)
