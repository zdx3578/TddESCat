"""Qualification by original offer, never by chosen step or revealed outcome."""
from copy import deepcopy
from unittest import TestCase

from tests.bench.v22_dispatch_audit import classify_effect, entries, prior_question, read_invoice
from tests.python.test_v22_dispatch_witnesses import experiment, roots
from tests.bench.v22_dispatch_witnesses import clauses, layer


def report():
    offer = experiment()
    offered, advanced = [2, -1, -1], [3, -1, -1]
    sources = roots()
    roles = clauses(offer, [], [], 3)
    restriction = layer(roles, sources, offered, advanced)
    old = dict(step=11, event="now", action=offered, progress=1, control=False,
               suppliers={"generated_route": dict(late=True, early=True)}, confirmation="a")
    due = prior_question(offer, restriction, 11)
    return dict(old, request=dict(due, kind="experiment", served=True, ranked=True, companion=False,
                                  changed=True, direct=True, service="authorized", cut=restriction,
                                  reused=0, handoff=None, current=None, pair=None))


class DispatchTests(TestCase):
    def test_no_unissued_counterfactual_receives_an_observed_level_change(self):
        row = report()
        r = entries([row])
        self.assertEqual(r["counts"]["dispatch"], 1)
        self.assertEqual(r["counts"]["changed"], 1)
        self.assertEqual(r["counts"]["missing_receipt"], 1)
        self.assertEqual(r["counts"]["observed_progress"], 1)
        self.assertEqual(r["counts"].get("paired_progress"), 0)
        self.assertEqual(r["cuts"]["one"]["tests"], 3)
        self.assertEqual(r["cuts"]["one"]["changed"], 1)
        self.assertEqual(r["cuts"]["confirmation"]["changed"], 2)
        self.assertEqual(r["cuts"]["all"]["changed"], 1)
        self.assertEqual(row["request"]["first_demand"], 3)
        self.assertEqual(row["request"]["sources"], 3)

    def test_unknown_payments_do_not_close_control_or_window_claims(self):
        self.assertIsNone(classify_effect(None))
        arm = dict(goal=True, member_results=[True], reads={"changed": 1},
                   throughout={"violations": []}, endpoint={"violations": []}, external={"changed": 2})
        self.assertTrue(classify_effect(arm)["safe"])
        arm["throughout"]["violations"] = [[1, 2, 3, 4, 5]]
        self.assertFalse(classify_effect(arm)["safe"])
        self.assertEqual(classify_effect(arm)["read_changes"], 1)

    def test_missing_identity_or_unrelated_progress_does_not_bind_a_pair(self):
        plan = dict(id="p", prefix="cut", selected=[6, 4, 3], alternative=[6, 3, 4],
                    mode="changed", served=True, generated_arm="selected", without=[6, 3, 4])
        record = dict(id="p", prefix="cut", selected=[6, 4, 3], alternative=[6, 3, 4],
                      progress=[0, 1], comparable=False, reproduced=True)
        reply = read_invoice(plan, record, {})
        self.assertEqual(reply["progress"], -1)
        self.assertIsNone(reply["target"])
        self.assertIsNone(read_invoice(plan, dict(record, reproduced=False), {})["progress"])
        self.assertIsNone(read_invoice(dict(plan, mode="indirect"), record, {})["progress"])
        self.assertRaises(ValueError, read_invoice, plan, dict(record, prefix="other"), {})

    def test_fresh_only_after_the_last_joint_premise_and_before_this_command(self):
        src = roots()
        role = clauses(experiment(), [], [], 3)
        invoice = layer(role, src, [2, -1, -1], [1, -1, -1])
        self.assertRaises(ValueError, prior_question, experiment(), invoice, 3)
        duplicate = deepcopy(invoice)
        duplicate["origins"]["c"]["step"] = 1
        self.assertRaises(ValueError, prior_question, experiment(), duplicate, 4)

    def test_indirect_command_is_paid_as_an_arbiter_effect_and_never_as_a_generated_control(self):
        from tests.bench.v22_dispatch_comparisons import contrast

        selected, alternative = [6, 1, 1], [6, 1, 2]
        plan = dict(id="p", selected=selected, alternative=[6, 2, 1], without=alternative,
                    served=False, mode="indirect", generated_arm="alternative",
                    goals=[[0, 0, 1, 2, 5]], predicted=dict(selected=[], alternative=[]))
        first = dict(levels_completed=0, frame=[[[1]]])
        after = dict(levels_completed=0, frame=[[[5]]])
        other = dict(levels_completed=1)
        evidence = dict(status="aligned", guid="g", card="c")
        arms = [(evidence, after), (dict(evidence, guid="b", card="a", status="boundary"), other)]
        report = contrast(plan, None, first, after, arms)
        self.assertIsNone(report["target"])
        self.assertEqual(report["arbiter_progress"], -1)
        self.assertIsNone(report["progress"])
        self.assertFalse(report["direct"])
        self.assertIsNone(contrast(plan, None, first, first, arms)["arbiter_progress"])
        missing = [arms[0], (dict(arms[1][0], status="divergent"), None)]
        self.assertIsNone(contrast(plan, None, first, after, missing)["arbiter_progress"])

    def test_unknown_mechanism_and_originally_protected_cells_cannot_gain_credit(self):
        from tests.bench.v22_dispatch_comparisons import contrast

        plan = dict(id="p", prefix="cut", selected=[1, -1, -1], alternative=[2, -1, -1], without=[2, -1, -1],
                    mode="changed", served=True, generated_arm="selected", goals=[[0, 0, 1, 5, 1]],
                    predicted=dict(selected=[[0, 0, 5]], alternative=[]))
        scope = dict(reads=[[2, 0, 1]], throughout=[[1, 0, 1]], endpoint=[[1, 0, 1]])
        first = dict(levels_completed=0, frame=[[[1, 1, 1]]])
        after = dict(levels_completed=0, frame=[[[2, 2, 1]], [[5, 1, 2]]])
        evidence = dict(status="aligned", guid="g", card="c")
        arms = [(evidence, after), (dict(evidence, guid="b", card="a"), first)]
        report = contrast(plan, scope, first, after, arms)
        self.assertEqual(report["target"], 1)
        self.assertEqual(report["safe"], 0)
        self.assertEqual(report["outside"], 1)
        self.assertEqual(report["selected"]["read_changes"], 1)
        self.assertEqual(report["selected"]["throughout"], 1)
        self.assertEqual(report["selected"]["endpoint"], 0)
        self.assertEqual(report["selected"]["outside_restored"], 1)
        self.assertEqual(report["selected"]["errors"], 1)
        self.assertEqual(report["alternative"]["errors"], 0)
        self.assertRaises(ValueError, contrast, plan, scope, first, after, [arms[0], arms[0]])

    def test_direct_impact_and_repeated_sources_are_counted_once_per_prefix(self):
        row = report()
        claim = row["request"]
        claim.update(qualification=dict(coverage="overlap", unavailable=["answer"]),
                     fresh=True, proposed=row["action"], first_issue=row["step"],
                     first_service=row["step"], pair=dict(reproduced=True, comparable=True, direct=True,
                         progress=0, arbiter_progress=0, target=1, safe=0, outside=2, proofs=[],
                         selected=dict(target=True, safe=False, outside=3, throughout=1, endpoint=0,
                                       matched=2, members=2, read_changes=1, errors=3, cells=10),
                         alternative=dict(target=False, safe=False, outside=1, throughout=0, endpoint=1,
                                          matched=1, members=2, read_changes=0, errors=1, cells=10)))
        results = entries([row])
        self.assertEqual(results["counts"]["progress_pairs"], 1)
        self.assertEqual(results["counts"]["arbiter_pairs"], 1)
        self.assertEqual(results["counts"]["independent_full_scope"], 0)
        self.assertEqual(results["cuts"]["equivalent"]["changed"], 2)
        self.assertEqual(results["cuts"]["equivalent"]["target_pairs"], 1)
        self.assertEqual(results["cuts"]["equivalent"]["target"], 1)
        self.assertEqual(results["arms"]["selected"]["errors"], 3)
        self.assertEqual(results["arms"]["alternative"]["errors"], 1)
        self.assertEqual(results["actions"]["2"]["direct"], 1)

    def test_unissued_and_no_opportunity_remain_in_the_visible_denominator(self):
        row = report()
        row.pop("request")
        row["menu"] = {2: dict(menus=1, unoffered=1), 3: dict(menus=1)}
        r = entries([row])
        self.assertEqual(r["counts"]["no_request"], 1)
        self.assertEqual(r["actions"]["2"]["issued"], 1)
        self.assertEqual(r["actions"]["3"]["menus"], 1)
        self.assertEqual(r["actions"]["7"]["menus"], 0)
        self.assertEqual(r["actions"]["7"]["issued"], 0)
        self.assertNotIn("causal_progress", r["counts"])
