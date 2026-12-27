"""Finite proof objects only. These are neither environment traces nor rewards."""

from copy import deepcopy
import unittest

from scripts.v14_public_validation import minimal_distinction_cover
from scripts.v19_discovery import (
    checked_delayed_route, checked_discovery_sources, checked_discovery_step, checked_discovery_window,
    checked_peer_census, checked_suffix_offers,
)
from tests.bench.v14_computation_process import canonical, digest


class PairedRouteTests(unittest.TestCase):
    def test_independent_suffix_minimum_beyond_64_and_tie_break(self):
        from scripts.v19_discovery import check_suffix_minimum

        rows = [[([1], "same")]*68 + [([k], str(k))] for k in (3, 4)]
        answer = ["a", "b"]
        check_suffix_minimum(rows, answer, [dict(lag=69, field="command")])
        with self.assertRaises(ValueError):
            check_suffix_minimum(rows, answer, [dict(lag=69, field="receipt")])
        rows[1][0] = ([2], "same")
        with self.assertRaises(ValueError):
            check_suffix_minimum(rows, answer, [dict(lag=69, field="command")])
        check_suffix_minimum(rows, answer, [dict(lag=1, field="command")])

    def setUp(self):
        early, test = [6, 17, 22], [2, -1, -1]
        observations = [dict(frame=key, shape=[2, 2], actions=[2]) for key in ("same", "first", "second")]
        common, left, right = ([canonical(o)] for o in observations)
        steps = [
            dict(left=1, right=2, left_successor=3, right_successor=4, left_output=common, right_output=common,
                 action=early, left_reads=["a"], right_reads=["b"]),
            dict(left=3, right=4, left_successor=5, right_successor=6, left_output=left, right_output=right,
                 action=test, left_reads=["c"], right_reads=["d"]),
        ]
        versions = {k: k+"1" for k in "abcd"}
        future = dict(steps=steps, distinction=dict(kind="output", left=left, right=right, label=test),
                      reads=list(versions), versions=versions, qualification="declared_model")
        delayed = dict(version=1, side="left", start=1, future=future, readout="final_frame_shape_and_menu")
        self.proof = dict(delayed=delayed, target=3, root=1, level=0)
        self.nodes = {
            1: dict(id=1, belief=[1], rank=1, action=early, scopes=[dict(versions={"a": "a1"})],
                    branches=[dict(next=2, label=common[0])]),
            2: dict(id=2, belief=[3], rank=0, branches=[], action=None),
        }
        self.note = dict(command=test, comparisons=[
            dict(complete=True, state=i, versions={k: versions[k]}, successors=[o])
            for i, k, o in zip((3, 4), "cd", observations[1:], strict=True)])
        self.prior = dict(available_actions=[6])
        self.edge = dict(source=dict(id=2, actions=[6]), action=early, receipts=[],
                         target=dict(id=4, **observations[0], labels=common))

    def test_ordered_full_click_command(self):
        self.assertEqual(checked_delayed_route(self.proof, self.note, self.nodes, self.prior), set())
        for field, replacement in (("action", [6, 17, 23]), ("belief", [2]), ("rank", 0),
                                   ("scopes", [dict(versions={"a": "replaced"})])):
            bad = deepcopy(self.nodes)
            bad[1][field] = replacement
            with self.subTest(field), self.assertRaises(ValueError):
                checked_delayed_route(self.proof, self.note, bad, self.prior)

    def test_no_alias_of_selected_prediction(self):
        for field, replacement in (("complete", False), ("state", 3), ("successors", [])):
            note = deepcopy(self.note)
            note["comparisons"][1][field] = replacement
            with self.subTest(field), self.assertRaises(ValueError):
                checked_delayed_route(self.proof, note, self.nodes, self.prior)

    def test_unknown_legality_and_version(self):
        for action in ([7, -1, -1], [6, 64, 2], [6, -1, 3]):
            proof = deepcopy(self.proof)
            proof["delayed"]["future"]["steps"][0]["action"] = action
            with self.subTest(action), self.assertRaises(ValueError):
                checked_delayed_route(proof, self.note, self.nodes, dict(available_actions=[6, 7]))
        self.proof["delayed"]["future"]["versions"]["b"] = None
        with self.assertRaises(ValueError):
            checked_delayed_route(self.proof, self.note, self.nodes, self.prior)

    def test_competing_preparation_requires_public_evidence(self):
        self.proof["delayed"]["peer"] = [self.edge]
        with self.assertRaises(ValueError):
            checked_peer_census(self.proof, None, None, frozen=True)

    def test_unregistered_offer_stays_blocked(self):
        arb = dict(candidates=[dict(reason="test_context_suffix", question="q")], served=["q"])
        with self.assertRaises(ValueError):
            checked_suffix_offers(dict(task_arbitration=arb), None, None, (), 0)


class TransferTests(unittest.TestCase):
    def setUp(self):
        pairs = [[[1, 1], [2, 0]], [[1, 0], [2, 2]]]
        self.sources = [
            dict(family="numeric_guard", event="first", reads=["x", "y"], pairs=pairs,
                 proof=minimal_distinction_cover([[2], [1]], ["x", "y"])),
            dict(family="count_decoder", event="second", reads=[], pairs=pairs,
                 proof=minimal_distinction_cover([[2], [1]], [[1, 2], [1, 3]])),
        ]
        base = dict(op="different", outer="all", inner="any")
        method = dict(version=1, programs=[base], sources=sorted(map(digest, self.sources)))
        chosen = dict(**base, left=["action", "id"], right=["menu"], recovery="requirement", quantifier="all")
        flags = [(False, False, False), (False, True, False), (True, False, False),
                 (True, True, False), (True, False, True)]
        arms = [dict(method=m, lower=l, reverse_order=r, elapsed_ns=1, work=1, attempts=1, executions=1,
                     status="verified", transfer=[], chosen=chosen) for m, l, r in flags]
        paths = [dict(accepted=True, program=chosen, source=None)]
        self.audit = dict(method=method, definition=digest(method), status="verified", comparison=arms,
                          work=1, executions=1, paths=paths)
        discovery = dict(version=1, sources=self.sources, learning="generated", obligations=[],
                         methods=[dict(cohort="held", audit=self.audit)])
        problem = dict(cohort="held", needs=[dict(action=dict(id=1))], strategies=[dict(menu=[2])])
        self.body = dict(phase="settled", frozen=False, discovery=discovery,
                         interventions=[], preservation_problems=[problem])

    def test_source_omission_and_cutoff(self):
        self.assertEqual(checked_discovery_sources(self.sources, ()), self.audit["method"]["sources"])
        with self.assertRaises(ValueError):
            checked_discovery_sources(self.sources, ["x"])
        for field in ("deletion", "selected", "requirements"):
            bad = deepcopy(self.sources)
            bad[0]["proof"][field] = bad[0]["proof"][field][1:]
            with self.subTest(field), self.assertRaises(ValueError):
                checked_discovery_sources(bad, ())

    def test_cannot_count_same_use_twice(self):
        self.sources[1]["event"] = self.sources[0]["event"]
        with self.assertRaises(ValueError):
            checked_discovery_window(self.body)

    def test_solver_trace_identity_cannot_move_to_a_later_intervention(self):
        material = self.sources[0]
        source = dict(material=material, definition=digest(material))
        check = dict(discovery_sources=[source])
        evidence = dict(recursive_discovery_version=1)
        audit = checked_discovery_step(evidence, check, dict(event_id="first", action=None), {}, 1)
        self.assertEqual(audit["sources"], [source["definition"]])
        with self.assertRaises(ValueError):
            checked_discovery_step(evidence, check, dict(event_id="second", action=None), {}, 1)

    def test_joint_port_obstruction_and_redundant_port(self):
        probe = dict(ports=[1, 2], bindings=[[0, 1, 2], [1, 0, 2]], mixed=[1, 1, 2],
                     requested=[1, 1], admissible=[[0, 1], [1, 0]])
        evidence = dict(recursive_discovery_version=1, discovery_obligations=[dict(witness=dict(probe=probe))])
        audit = checked_discovery_step(evidence, evidence, dict(event_id="label", action=None), {}, 1)
        self.assertEqual(audit["role_obligations"], 1)
        probe["deletion"] = [dict(omitted=i, assignment=row)
                             for i, row in enumerate([probe["mixed"], *probe["bindings"]], 1)]
        checked_discovery_step(evidence, evidence, dict(event_id="label", action=None), {}, 1)
        probe["deletion"][1]["assignment"] = probe["bindings"][1]
        with self.assertRaises(ValueError):
            checked_discovery_step(evidence, evidence, dict(event_id="label", action=None), {}, 1)
        del probe["deletion"]
        probe.update(ports=[1, 2, 3], requested=probe["mixed"], admissible=probe["bindings"])
        with self.assertRaises(ValueError):
            checked_discovery_step(evidence, evidence, dict(event_id="label", action=None), {}, 1)

    def test_base_search_is_a_real_producer_and_has_no_fallback(self):
        from scripts.v14_public_diagnosis_audit import preservation_problem
        from scripts.v19_discovery import checked_transfers
        from scripts.v19_method_order import replay_order

        task = dict(needs=[dict(action=dict(id=1))], strategies=[dict(menu=[2], event="x")])
        grammar = dict(version=1, programs=[dict(op=op, outer="all", inner="any")
                                            for op in ("equal", "different")], sources=[])
        status, paths, executions, work = replay_order(task, {}, cold=True, version=4)
        audit = dict(method=grammar, definition=digest(grammar), status=status, paths=paths, executions=executions,
                     work=work, problem=digest(task), primary="base_search", producer="base_search", elapsed_ns=1)
        result, cover = preservation_problem(**task)
        row = dict(task, cohort="public", status=result, cover=cover)
        methods = [dict(cohort="public", audit=audit)]
        checked_transfers([row], methods, [], 4)
        for field, value in (("producer", "fallback"), ("status", "unresolved"), ("work", 0), ("problem", "x")):
            bad = dict(methods[0], audit=dict(audit, **{field: value}))
            with self.assertRaises(ValueError):
                checked_transfers([row], [bad], [], 4)
        task = dict(needs=[dict(action=dict(id=i)) for i in range(1, 102)],
                    strategies=[dict(menu=[1], event=str(i)) for i in range(101)])
        status, paths, executions, work = replay_order(task, {}, cold=True, version=4)
        self.assertEqual(status, "work_limit")
        audit.update(status=status, paths=paths, executions=executions, work=work, problem=digest(task), producer=None)
        checked_transfers([dict(task, cohort="public", status="pending_method", cover=None)], methods, [], 4)
        with self.assertRaises(ValueError):
            checked_transfers([dict(task, cohort="public", status=result, cover=cover)], methods, [], 4)

    def test_nonproducers_do_not_enter_order_learning(self):
        from scripts.v19_discovery import checked_transfers
        from scripts.v19_method_order import checked_lane

        traces = [dict(event="a"), dict(event="b")]
        sources = sorted(map(digest, traces))
        task = dict(needs=[dict(action=dict(id=1))], strategies=[dict(menu=[2], event="x")])
        method = dict(version=1, programs=[dict(op="different", outer="all", inner="any")], sources=sources)
        audit = dict(status="withdrawn", reason="changed_definition", method=method, problem=digest(task),
                     definition="stale", actual=digest(method), invalid_sources=["stale"], producer=None)
        row = dict(task, status="pending_method", cover=None, cohort="held")
        methods = [dict(cohort="held", audit=audit)]
        checked_transfers([row], methods, sources, 4)
        body = dict(preservation_problems=[row], discovery=dict(version=4, sources=traces, methods=methods))
        checked_lane(None, body)
        for change in (dict(producer="default_order"), dict(invalid_sources=[]), dict(paths=[]),
                       dict(definition=digest(method)), dict(status="not_triggered")):
            with self.assertRaises(ValueError):
                checked_transfers([row], [dict(methods[0], audit=dict(audit, **change))], sources, 4)
        row.update(strategies=[dict(menu=None)], status="await_readable_menu")
        methods[0]["audit"] = dict(status="not_triggered", reason="await_readable_menu")
        checked_lane(None, body)
        methods[0]["audit"]["producer"] = "fallback"
        with self.assertRaises(ValueError):
            checked_lane(None, body)

    def test_transfer_arms_and_recovery(self):
        checked_discovery_window(self.body)
        self.audit["comparison"].pop()
        with self.assertRaises(ValueError):
            checked_discovery_window(self.body)

    def test_verified_primary_cannot_be_replaced_by_the_comparison_arm(self):
        self.body["discovery"]["version"] = 2
        self.audit.update(primary="default_order", producer="default_order", elapsed_ns=1)
        checked_discovery_window(self.body)
        self.audit["producer"] = "learned_order"
        with self.assertRaises(ValueError):
            checked_discovery_window(self.body)
        self.audit.update(primary="learned_order", rewrite=dict(order={}, elapsed_ns=1, status="verified",
                          work=1, executions=1, paths=self.audit["paths"]))
        self.audit["comparison"][2].update(work=2, attempts=4)
        checked_discovery_window(self.body)
        self.audit["work"] = 2
        with self.assertRaises(ValueError):
            checked_discovery_window(self.body)

    def test_hidden_strategy_is_not_a_new_requirement(self):
        self.audit["paths"][0]["program"]["recovery"] = "strategy"
        with self.assertRaises(ValueError):
            checked_discovery_window(self.body)


if __name__ == "__main__":
    unittest.main()


class FamilyControlTests(unittest.TestCase):
    def test_all_worlds_must_follow_the_same_first_action_and_pooled_read(self):
        from scripts.v19_discovery import checked_family_control
        from tests.bench.v14_computation_process import canonical

        commands = [[i, -1, -1] for i in (1, 1, 2, 3)]
        wire = dict(states=list(range(1, 6)), goal=[5], belief=[1, 2], max_work=None, versions={},
                    enabled=[dict(state=i, actions=[a] if a else [])
                             for i, a in enumerate([*commands, None], 1)],
                    observations=[dict(state=i, labels=["start" if i < 3 else str(i)]) for i in range(1, 6)],
                    transitions=[dict(state=i, action=a, successors=[s], domain="proven", complete=True,
                                      failed=False, reads=[])
                                 for i, (a, s) in enumerate(zip(commands, [3, 4, 5, 5]), 1)])
        proof = canonical(wire)
        domain = dict(projection=proof, goal_ref="g")
        arbitration = dict(candidates=[dict(root_consequence=dict(domain=domain))], planning_proofs={proof: wire})
        frontier = dict(action=commands[0], visible=2, hidden="infeasible", gain="enables_completion")
        family = dict(status="solved", command=commands[0], scope="declared_model", chosen=True, elapsed_ns=1,
                      work=15, complete=True, prior_rank=2, rank=2, front=[frontier])
        query = dict(projection=proof, goal="g", family=family)
        checked_family_control(query, arbitration)
        for change in (dict(command=commands[2]), dict(rank=1), dict(scope="all_worlds"),
                       dict(front=[dict(frontier, hidden=2)]), dict(status="incomplete")):
            with self.assertRaises(ValueError):
                checked_family_control(dict(query, family=dict(family, **change)), arbitration)


class WindowRoutingTests(unittest.TestCase):
    def test_grouped_residuals_and_reordered_reader(self):
        from scripts.v14_public_diagnosis_audit import checked_request_routing

        def request(key, refs):
            return dict(id=key, owner="construction", scope=["game", 1, [2, 2]], window="w",
                        source=dict(kind="retained_input_conflict", events=refs))

        groups = {"u": "one", "v": "two", "again": "one"}
        q = dict(window="final", phase=1, old=2, new=3)
        routing = dict(version=1, original=["a", "x", "z"], ordered=["z", "x", "a"],
                       moves=[dict(before="a", preferred="z", reason="more_independent_residual_groups")],
                       evidence=[dict(id="a", events=["again", "u"], groups=["one"], missing=[], domains=1),
                                 dict(id="z", events=["u", "v"], groups=["one", "two"], missing=[], domains=1)])
        body = dict(id="w", discovery=dict(version=4), request_routing=routing,
                    interventions=[dict(event=e, residuals=[q, q]) for e in groups],
                    pressure=dict(cognitive=dict(residual_reads=6, residual_phase_color_domains=1,
                                                 unread_interventions=0)),
                    pending_requests=[request("z", ["u", "v"]), dict(id="x", owner="preservation"),
                                      request("a", ["u", "again"])])
        checked_request_routing(body, groups)
        current = deepcopy(body)
        current["request_routing"]["version"] = 2
        for record in current["request_routing"]["evidence"]:
            record["origin"] = "w"
        proof = checked_request_routing(current, groups, previous={})
        self.assertEqual(proof["z"], {e: [["final", 1, 2, 3]] for e in ("u", "v")})
        next_window = dict(current, id="later", interventions=[], pressure=dict(
            cognitive=dict(residual_reads=0, residual_phase_color_domains=0, unread_interventions=0)))
        self.assertEqual(proof, checked_request_routing(next_window, groups, previous=proof))
        for stale in ({}, dict(proof, a={"invalid": []}), dict(proof, z={"u": []})):
            with self.assertRaises(ValueError):
                checked_request_routing(next_window, groups, previous=stale)
        for changed in (dict(groups, v="one"), dict(groups, v=None)):
            with self.assertRaises(ValueError):
                checked_request_routing(next_window, changed, previous=proof)
        for changed in (dict(groups, v="one"), dict(groups, v=None)):
            with self.assertRaises(ValueError):
                checked_request_routing(body, changed)
        with self.assertRaises(ValueError):
            checked_request_routing(dict(body, pending_requests=body["pending_requests"][::-1]), groups)
        with self.assertRaises(ValueError):
            checked_request_routing(dict(body, request_routing=dict(routing, moves=[])), groups)
        body["pressure"]["cognitive"]["residual_reads"] += 1
        with self.assertRaises(ValueError):
            checked_request_routing(body, groups)
