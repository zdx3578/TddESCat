"""Finite domains only. No emulator, dispatches or game evidence."""

import unittest
from itertools import product

from scripts.v19_context import (
    accepts, change_readout, check_program, experiment_report, minimum_columns, separation_witnesses,
)
from scripts.v19_discovery import checked_discovery_step
from tests.bench.v14_computation_process import canonical


class ContextTests(unittest.TestCase):
    def test_sources_and_unpaid_remaining_order(self):
        from scripts.v19_context import source_review
        from scripts.v14_public_prefix import check_pending_order

        review = source_review({"e": "g", "x": "g"}, "e", ["initial", "x"], 0, 1)
        self.assertEqual((review["source"]["status"], review["source"]["missing"], review["review"]),
                         ("overlap", ["initial"], "recheck_conflict"))
        self.assertEqual(source_review({"e": "g"}, "e", ["initial"], 0, 0)["review"], "resolve_sources")
        r = [dict(id=i, owner="construction", window="w") for i in ("z", "done", "a")]
        state = dict(request_order_version=1, pending_requests=r[::2], retired_requests=["done"], last_consumptions=[r[1]])
        self.assertEqual(check_pending_order(state, r), [r[1]])
        for bad in (dict(pending_requests=r[::-2]), dict(last_consumptions=[]), dict(retired_requests=[])):
            with self.assertRaises(ValueError):
                check_pending_order(dict(state, **bad), r)

    def test_carry_does_not_allow_midwindow_evidence_substitution(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from scripts.v14_public_prefix import committed_action_verdicts

        requests = [dict(id="q", owner="construction", window="w")]
        state = dict(request_order_version=1, record="r", pending_requests=requests,
                     retired_requests=[], construction_evidence={"q": {"e": [["final", -1, 0, 1]]}})
        data = {"r": dict(pending_requests=requests)}
        for key, parent in (("last", "mid"), ("mid", "start"), ("start", None)):
            data[key] = dict(self_diagnosis=state.copy(), parent=parent)
        session = dict(request_order_version=1, window_carry_version=1)
        with TemporaryDirectory() as d, patch("scripts.v14_public_prefix.public_blob",
                side_effect=lambda public, ref: json.dumps(data[ref])), patch(
                "scripts.v14_public_prefix.read_public_file", return_value=(json.dumps(session),)):
            public = Path(d)
            (public / "learning").mkdir()
            (public / "learning/session.json").touch()
            self.assertEqual(committed_action_verdicts(public, "last"), {})
            for replacement in ({}, {"q": {"other": None}}, None):
                data["mid"]["self_diagnosis"]["construction_evidence"] = replacement
                with self.assertRaisesRegex(ValueError, "Changed construction evidence"):
                    committed_action_verdicts(public, "last")

    def test_reconstruct_construction_reentry_from_original_and_receipt(self):
        from tests.bench.v14_computation_process import digest
        from scripts.v14_public_diagnosis_audit import checked_construction_attempts as verify
        raw = dict(id="root", window="w5", owner="construction", question="q", catalog="c",
                   scope=["game", 1, [2, 3]], source=dict(kind="repeated_unexplained_read", events=["a", "b"]))
        receipt = dict(id="root", window="w5", owner="construction", event="e6",
                       status="public_scope_changed", proof="proof6")
        basis = {"root": {"a": [["final", -1, 1, 2]]}}
        events = [dict(event=f"e{i}", check="ok", public_observation=dict(
            after=dict(state="NOT_FINISHED", levels_completed=level), phases=[dict(shape=[2, 3])]))
            for i, level in [(6, 2), (7, 2), (8, 1)]]
        cold = dict(id="w10", game="game", phase="settled", proposals=[], interventions=events[:2],
                    pending_requests=[], construction_superseded=[])
        waiting, inherited = verify(cold, {"root": raw}, {"root": receipt}, {"root"}, {}, basis)
        self.assertEqual(inherited, {})
        self.assertEqual(waiting[digest(["q", raw["source"]["kind"], None])]["proof"], "proof6")
        self.assertEqual(verify(cold, {}, {}, {"root"}, waiting, {}), (waiting, {}))
        support = ["a", "b", "e6", "e8"]
        key = digest(["construction-attempt", "root", support])
        continuation = dict(parent="root", root="root", event="e6", status=receipt["status"], proof="proof6",
                            support=support, trigger=["e8"], reason="scope_returned", proposal=None)
        retry = dict(raw, id=key, window="w10", continuation=continuation)
        active = dict(cold, interventions=events, pending_requests=[retry])
        self.assertEqual(verify(active, {}, {}, {"root"}, waiting, {}), ({}, {key: basis["root"]}))
        for patch in (dict(proof="wrong"), dict(parent="bad"), dict(event="e7"), dict(trigger=["e6"]),
                      dict(support=support[:-1]), dict(status="no_construction_work")):
            altered = dict(retry, continuation=dict(continuation, **patch))
            with self.assertRaises(ValueError):
                verify(dict(active, pending_requests=[altered]), {}, {}, {"root"}, waiting, {})
        for invalid in (dict(interventions=events[:2]), dict(pending_requests=[]),
                        dict(pending_requests=[retry, retry]), dict(phase="cognitive_timeout")):
            with self.assertRaises(ValueError):
                verify(dict(active, **invalid), {}, {}, {"root"}, waiting, {})
        with self.assertRaises(ValueError):
            verify(active, {}, {}, {key}, waiting, {})
        offer = dict(raw, window="w10", source=dict(kind=raw["source"]["kind"], events=["a", "e6", "e7"]))
        offer["id"] = digest([offer["question"], offer["catalog"], offer["scope"], offer["source"]])
        self.assertEqual(verify(dict(cold, proposals=[offer], pending_requests=[offer]), {}, {}, set(), {}, {}),
                         ({}, {}))
        recent = ["a", "b", "e6", "e7"]
        second = digest(["construction-attempt", "root", recent])
        reply = dict(retry, id=second, source=dict(raw["source"], events=["a", "b", "e7"]),
                     continuation=dict(continuation, support=recent, trigger=["e7"],
                                       reason="new_source", proposal=offer["id"]))
        newest = dict(active, proposals=[offer], pending_requests=[reply])
        self.assertEqual(verify(newest, {}, {}, set(), waiting, {}), ({}, {second: basis["root"]}))
        with self.assertRaises(ValueError):
            verify(dict(newest, proposals=[dict(offer, id="wrong")]), {}, {}, set(), waiting, {})
        wrong = dict(offer, catalog="replaced")
        wrong["id"] = digest([wrong["question"], wrong["catalog"], wrong["scope"], wrong["source"]])
        changed = dict(cold, proposals=[wrong], pending_requests=[wrong],
                       construction_superseded=[dict(prior="root", replacement=wrong["id"])])
        self.assertEqual(verify(changed, {}, {}, set(), waiting, {}), ({}, {}))
        with self.assertRaises(ValueError):
            verify(dict(changed, construction_superseded=[]), {}, {}, set(), waiting, {})

    def test_revision_protection_is_limited_to_current_service(self):
        from scripts.v19_context import revision_continuations

        probe = dict(question="repair", source="relation", reason="test_context_transfer",
                     subject=[dict(revision_review=True)], control=False)
        for source in ("repeat_confirmation", "program"):
            offers = [probe, dict(question="paid", source=source, control=source == "program")]
            self.assertEqual(revision_continuations(offers, {"other"}, 1), set())
            self.assertEqual(revision_continuations(offers, {"other"}, 2), {"repair"})
            self.assertEqual(revision_continuations(offers, {"paid"}, 2), set())
            self.assertEqual(revision_continuations(offers, {"other"}, 3), {"repair"})
            self.assertEqual(revision_continuations(offers, {"paid"}, 3), set())
            self.assertEqual(revision_continuations(offers, {"other"}, 4), {"repair"})
            self.assertEqual(revision_continuations(offers, {"paid"}, 4), set())
        self.assertEqual(revision_continuations([dict(probe, subject=[{}])], {"other"}, 2), set())
        with self.assertRaises(ValueError):
            revision_continuations(offers, {"other"}, True)

    def test_first_review_recomputes_the_repaired_key_and_cutoff(self):
        from scripts.v19_context import first_revision_review
        rows = [dict(event=str(i), summary="shared", command=k) for i, k in enumerate([1, 2, 1, 3])]
        cols = [dict(lag=0, field="command")]
        self.assertTrue(first_revision_review(rows, 1, cols, "3", ["0", "1"], "B"))
        self.assertFalse(first_revision_review(rows, 1, cols, "3", ["0", "1"], None))
        self.assertFalse(first_revision_review(rows, 1, cols, "3", ["3"], "B"))
        self.assertFalse(first_revision_review(rows, 1, cols, "2", ["0"], "B"))
        rows[2]["command"] = 3
        self.assertFalse(first_revision_review(rows, 1, cols, "3", ["0", "1"], "B"))

    def test_only_the_executed_command_consumes_a_repaired_binding(self):
        from scripts.v19_context import first_revision_review
        rows = [dict(event=str(i), summary="shared", command=k)
                for i, k in enumerate([[1, -1, -1], [3, -1, -1], [1, -1, -1], [6, 3, 5]])]
        def review(command):
            return first_revision_review(rows, 1, [], "3", ["0", "1"], "B", command=command)
        self.assertTrue(review([3, -1, -1]))
        self.assertTrue(review([6, 3, 4]))
        self.assertFalse(review([6, 3, 5]))
        rows[2]["summary"] = "different input"
        self.assertTrue(review([6, 3, 5]))

    def test_only_the_specific_refuted_child_can_claim_a_changed_dispatch(self):
        from scripts.v19_context import revision_lineages

        original = dict(definition="a", scope="local", question="q", outcome="context_refuted", outside=True,
                        expected="x", actual="y", post_receipt=dict(runtime="refined", definition="b", deletion=[]))
        use = dict(question="child", definition="b", scope="local", before="later", outside=True, selected=True,
                   expected="y", actual="y", outcome="context_supported",
                   rebound=dict(reason="context_refuted", cutoff="failed"))
        ranking = dict(status="compared", actual=dict(question="child"), command_changed=True)
        steps = [dict(event="failed", contexts=[original]),
                 dict(event="later", contexts=[dict(use, definition="other")], rebound_ranking=ranking),
                 dict(event="rebound", contexts=[use], rebound_ranking=ranking)]
        result = revision_lineages(steps)
        self.assertEqual([r["event"] for r in result[0]["uses"]], ["rebound"])
        self.assertTrue(result[0]["uses"][0]["command_changed"])
        self.assertTrue(result[0]["uses"][0]["changed_and_supported"])
        self.assertIsNone(result[0]["parent_publication"])
        original["rebound"] = dict(reason="context_supported", cutoff="prior")
        self.assertEqual(revision_lineages(steps)[0]["parent_publication"]["cutoff"], "prior")
        self.assertTrue(result[0]["uses"][0]["prediction_changed"])
        use["expected"] = "x"
        self.assertFalse(revision_lineages(steps)[0]["uses"][0]["changed_and_supported"])
        self.assertFalse(revision_lineages(steps)[0]["uses"][0]["prediction_changed"])
        ranking["actual"]["question"] = "other"
        self.assertFalse(revision_lineages(steps)[0]["uses"][0]["command_changed"])

    def test_review_priority_does_not_turn_a_companion_into_the_leader(self):
        from scripts.v19_context import revision_lineages, review_priority_dependency
        action = {"id": 3}
        priority = dict(question="child", actual=dict(question="endpoint", action=action),
                        without_priority=dict(question="visual", action={"id": 1}), command_changed=True)
        parent = dict(definition="a", scope="local", question="q", outcome="context_refuted", outside=True,
                      expected="x", actual="y", post_receipt=dict(runtime="refined", definition="b", deletion=[]))
        use = dict(question="child", definition="b", scope="local", before="later", outside=True, selected=False,
                   expected="y", actual="y", outcome="context_supported", command=[3, -1, -1], revision_review=True,
                   rebound=dict(reason="context_refuted", cutoff="failed"), review_priority=priority)
        steps = [dict(event="failed", contexts=[parent]), dict(event="later", action=action, contexts=[use])]
        row = revision_lineages(steps)[0]["uses"][0]
        self.assertTrue(row["review_priority"]["command_changed"])
        self.assertFalse(row["changed_and_supported"])
        for bad in [dict(use, selected=True), dict(use, question="other"), dict(use, outcome="not_served"),
                    dict(use, command=[6, 1, 2]), dict(use, revision_review=False),
                    dict(use, review_priority=dict(priority, command_changed=False))]:
            with self.assertRaises(ValueError):
                revision_lineages([steps[0], dict(steps[1], contexts=[bad])])
        old = dict(revision_service_version=3, action_comparison_version=3, service_vote_version=1,
                   candidates=[], ranking_ready=[], branch_continuations=["child"])
        self.assertIsNone(review_priority_dependency(old, "child"))
        with self.assertRaises(ValueError):
            review_priority_dependency(dict(old, revision_service_version=4), "child")

    def test_review_priority_does_not_start_an_unranked_spatial_experiment(self):
        from copy import deepcopy
        from scripts.v19_context import review_priority_dependency

        def offer(id_, q, source, reason, subject):
            return dict(action={"id": id_}, question=q, source=source, reason=reason, subject=subject,
                        comparison_scope="same", ready=True, control=False, unit="observation",
                        unvisited=False, separation=0, information=0, contrast=False)

        review = offer(2, "review", "relation", "test_context_transfer", [{"revision_review": True}])
        ordinary = offer(1, "ordinary", "base", "coverage", [])
        spatial = offer(1, "probe", "spatial", "experiment_on_unknown_visual_effect", ["effect", [1, 1]])
        ranked = ["ordinary", "review"]
        comparison = dict(scope="same", scopes=["same"], unit="fair_service",
                          rows=[dict(action=[2, -1, -1], question="review", science=None, goal=None, consequences=[])],
                          unknown=[[2, -1, -1]], winner=[2, -1, -1], reason="only_in_service_domain",
                          opportunities=dict(duties=["3:branch:review"], eligible=[1], conflict=None))
        ballot = dict(revision_service_version=4, action_comparison_version=3, service_vote_version=1,
                      spatial_start_version=4, history_starts=[], history_continuations=[], visual_continuations=[],
                      spatial_starts=[], branch_continuations=["review"], served=["review"], choice=review,
                      candidates=[review, spatial, ordinary], ready=ranked, ranking_ready=ranked, service_index=0,
                      comparison_before="before", remaining_actions=3, comparison=comparison)
        original = deepcopy(ballot)
        result = review_priority_dependency(ballot, "review")
        self.assertEqual(result["actual"]["question"], "review")
        self.assertEqual(result["without_priority"]["question"], "ordinary")
        self.assertTrue(result["command_changed"])
        self.assertEqual(ballot, original)
        # An already ranked spatial option may still compete on merit.
        # It did not own start priority in this vote.
        all_ranked = ranked+["probe"]
        active = dict(ballot, ready=all_ranked, ranking_ready=all_ranked,
                      candidates=[review, dict(spatial, action={"id": 3}), ordinary])
        self.assertEqual(review_priority_dependency(active, "review")["without_priority"]["question"], "ordinary")
        with self.assertRaisesRegex(ValueError, "spatial experiment start"):
            review_priority_dependency(dict(ballot, spatial_starts=["probe"]), "review")
        with self.assertRaises(ValueError):
            review_priority_dependency(dict(ballot, comparison=dict(comparison, winner=[1, -1, -1])), "review")

    def test_translation_and_direction(self):
        def grid(*rows):
            return dict(state="NOT_FINISHED", levels_completed=1, available_actions=[1], frame=[[r] for r in rows])

        a, b, c = [1, 0, 0], [0, 1, 0], [0, 0, 1]
        f = change_readout(grid(a), grid(b))
        self.assertEqual(f, change_readout(grid(b), grid(c)))
        self.assertNotEqual(change_readout(grid(a), grid(b), spatial=True)["spatial"],
                            change_readout(grid(b), grid(c), spatial=True)["spatial"])
        self.assertEqual(f["summary"], change_readout(grid(b), grid(a))["summary"])
        self.assertNotEqual(f["detail"], change_readout(grid(b), grid(a))["detail"])
        self.assertNotEqual(change_readout(grid(b), grid(a, b)), change_readout(grid(b), grid(c, b)))
        self.assertIsNone(change_readout(grid(a), grid([1])))

    def test_column_cost_and_conflict(self):
        def row(a, d):
            return dict(command=a, detail=d)

        rows = [row(0, "x"), row(1, "b"), row(2, "A"), row(1, "y"), row(1, "b"), row(2, "B")]
        self.assertEqual(minimum_columns(rows, [1, 4], 1), [dict(lag=1, field="command")])
        with self.assertRaises(ValueError):
            minimum_columns(rows, [1, 4], 0)
        rows[1]["detail"] = "c"
        self.assertEqual(minimum_columns(rows, [1, 4], 1), [dict(lag=0, field="detail")])

    def test_every_retained_column_has_a_distinct_obstruction(self):
        cases = [dict(event=e, key=k, answer=v) for e, k, v in [
            ("a", [0, 0], "X"), ("b", [1, 0], "Y"), ("c", [0, 1], "Y")]]
        material = dict(selected=["x", "y"], cases=cases)
        self.assertEqual([r["responses"] for r in separation_witnesses(material)], [["a", "b"], ["a", "c"]])
        cases.pop()
        with self.assertRaises(ValueError):
            separation_witnesses(material)

    def test_boolean_product_against_all_homomorphisms(self):
        for n in range(1, 4):
            domain = list(product(range(2), repeat=n))
            representatives = domain[1:len(domain)//2]
            for output in product(range(2), repeat=4):
                examples = list(zip(domain[0], domain[1], domain[-2], domain[-1]))
                answers = []
                for bits in product(range(2), repeat=len(representatives)):
                    interpretation = {domain[0]: 0, domain[-1]: 1}
                    for x, b in zip(representatives, bits):
                        interpretation[x] = b
                        interpretation[tuple(1-i for i in x)] = 1-b
                    answers.append(tuple(interpretation[x] for x in zip(*examples)))
                self.assertEqual(accepts(examples, output), output in answers)

    def test_branch_rejects_rival_and_lost_witness(self):
        cases = [dict(key=[i, j], answer=str(i ^ j)) for i, j in product(range(2), repeat=2)]
        atoms = [dict(port=i, value=1) for i in (1, 2)]
        programs = [dict(answer=a, groups=[[1, 2]]) for a in ("0", "1")]
        for case in cases:
            self.assertEqual(check_program(cases, case["key"], dict(atoms=atoms, programs=programs)),
                             case["answer"])
        programs[0]["groups"] = [[1], [1]]
        with self.assertRaises(ValueError):
            check_program(cases, [1, 0], dict(atoms=atoms, programs=programs))
        cases[-1]["answer"] = "1"
        programs[0]["groups"], programs[1]["groups"] = [[1]], [[1, 2, 3]]
        with self.assertRaises(ValueError):
            check_program(cases, [0, 0], dict(atoms=atoms, programs=programs))

    def test_no_credit_for_an_unserved_proposal_or_a_refit(self):
        def step(i, served, definition="a", outcome="context_supported"):
            return dict(event=i, contexts=[dict(scope="scope", binding="binding", definition=definition,
                                                expected="value", selected=served, columns=[],
                                                outcome=outcome if served else "not_served")])

        results = experiment_report([step(1, False), step(2, True), step(3, True, outcome="context_refuted"),
                                     step(4, True, "b")])
        self.assertEqual([results[k] for k in ("offers", "served", "repeated_bindings", "same_definition")],
                         [4, 3, 2, 1])
        self.assertTrue(results["observations"][-1]["after_refutation"])
        self.assertEqual(results["observations"][-1]["reuse"], "refit_same_prediction")

    def test_omitted_candidate_is_not_an_empty_audit(self):
        arb = dict(candidates=[dict(reason="test_context_transfer", question=canonical("test"))])
        with self.assertRaises(ValueError):
            checked_discovery_step(dict(task_arbitration=arb), {}, {}, {}, 2)
