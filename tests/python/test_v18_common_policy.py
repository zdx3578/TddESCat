"""Finite policy certificates only. No public environment or receipt fixtures."""

from copy import deepcopy
import unittest

from scripts.v14_public_validation import checked_policy_conflict, minimal_distinction_cover, prepared_policy_probes
from tests.bench.check_real_public import projection_guarantees
from scripts.v18_capability_evidence import same_answer_conflict, grant_result, CapabilityEvidence


class CommonPolicyTest(unittest.TestCase):
    def setUp(self):
        commands = {1: [1], 2: [1], 3: [2], 4: [3], 5: []}
        self.proof = dict(
            states=list(commands), max_work=None, goal=[5], belief=[1, 2], versions={},
            enabled=[dict(state=i, actions=[[a] for a in actions]) for i, actions in commands.items()],
            observations=[dict(state=i, labels=[label]) for i, label in enumerate("aabbc", 1)],
            transitions=[dict(state=i, action=[a], successors=[j], domain="proven", complete=True,
                              failed=False, reads=[]) for i, a, j in ((1, 1, 3), (2, 1, 4), (3, 2, 5), (4, 3, 5))])
        deletion = [dict(state=i, other=[3-i], action=[1], rank=2) for i in (1, 2)]
        self.query = dict(proof=self.proof, columns=[[True, False]], conflict=dict(
            status="conflict", core=[1, 2], deletion=deletion, cover=minimal_distinction_cover([[1]], [[1, 2]])))

    def test_visible_graph_work_is_bounded_by_the_audited_prefix(self):
        from scripts.v18_public_pair import prefix_workload

        def measure(proof):
            work = {}
            projection_guarantees(proof, workload=work)
            return work

        unresolved = measure(self.proof)
        self.assertEqual((unresolved["beliefs"], unresolved["visible_branches"], unresolved["root_rank"]), (2, 1, None))
        self.proof["observations"][3]["labels"] = ["different"]
        solved = measure(self.proof)
        self.assertEqual((solved["beliefs"], solved["visible_branches"], solved["root_rank"]), (4, 4, 2))
        cut = measure(dict(self.proof, max_work=0))
        self.assertTrue(cut["interrupted"])
        self.assertEqual(cut["common_commands_examined"], 0)
        graphs = dict(ranked_rows=2, ranked_commands=1, projected_sources=2, proofs=dict(a=solved, b=unresolved))
        series = [dict(event=i, decision_seconds=i, checked_projection=graphs if i else None) for i in range(4)]
        first = prefix_workload(series, {0})
        self.assertIsNone(first["graph_counts"])
        self.assertIsNone(first["times"]["confirmed_to_decision_seconds"]["total"])
        self.assertEqual(first["times"]["decision_seconds"]["total"], 0)
        summary = prefix_workload(series, {0, 1})
        self.assertEqual(summary["times"]["decision_seconds"]["total"], 1)
        self.assertEqual(summary["graph_counts"]["proofs"], 2)
        self.assertEqual(summary["graph_counts"]["visible_branches"], 5)
        self.assertEqual(summary["graph_counts"]["ranked_rows"], 2)
        with self.assertRaises(ValueError):
            prefix_workload(series + series, {0})

    def test_same_visible_output_needs_a_distinction(self):
        checked_policy_conflict(self.query)
        broken = deepcopy(self.query)
        broken["conflict"]["deletion"][1]["rank"] = 1
        with self.assertRaises(ValueError):
            checked_policy_conflict(broken)

    def test_conservative_witness_and_credit(self):
        checked_policy_conflict(self.query)
        self.assertEqual(same_answer_conflict(self.query), dict(action=[1], core=[1, 2], answer="b", successors=[3, 4]))
        self.proof["transitions"][1]["complete"] = False
        self.assertIsNone(same_answer_conflict(self.query))
        self.proof["transitions"][1]["complete"] = True
        self.proof["observations"][3]["labels"] = ["different"]
        self.assertIsNone(same_answer_conflict(self.query))
        self.assertFalse(CapabilityEvidence().report()["evidence"]["grant_reuse"]["readings"])
        for status in ("supported", "refuted", "unread"):
            for outside in (True, False):
                for group in (1, 2):
                    def result(valid, conflict):
                        return grant_result(verified=valid, conflict=conflict, status=status,
                                            outside=outside, group=group, origin_group=1)
                    self.assertEqual(result(False, False), "unverified")
                    self.assertEqual(result(True, True), "unverified")
                    self.assertEqual(result(True, False) == "supported", status == "supported" and outside and group != 1)

    def test_distinct_observations_allow_common_control(self):
        self.proof["observations"][3]["labels"] = ["different"]
        _, ranks, missing, interrupted = projection_guarantees(self.proof)
        self.assertEqual(ranks[frozenset([1, 2])], 2)
        self.assertFalse(missing or interrupted)
        with self.assertRaises(ValueError):
            checked_policy_conflict(self.query)

    def test_unfinished_search_is_not_a_conflict(self):
        self.proof["transitions"][1]["complete"] = False
        with self.assertRaises(ValueError):
            checked_policy_conflict(self.query)

    def test_information_cells_require_complete_coverage_and_a_restored_policy(self):
        groups = [dict(signature=[], members=[1, 2], result=self.query["conflict"])]
        cells = [dict(signature=[i == 1], members=[i], result=dict(status="solved", rank=2, action=[1]))
                 for i in (2, 1)]
        ref = dict(version=1, status="separated", roots=[1, 2], columns=self.query["columns"], readable=[1],
                   rounds=[dict(selected=[], groups=groups), dict(selected=[1], groups=cells)],
                   groups=cells, cover=self.query["conflict"]["cover"])
        q = dict(self.query, refinement=ref, probes=[])
        checked_policy_conflict(q)
        for alteration in (dict(groups=cells[:1]), dict(readable=[]), dict(rounds=ref["rounds"][:1]),
                           dict(cover=minimal_distinction_cover([], []))):
            with self.assertRaises(ValueError):
                checked_policy_conflict(dict(q, refinement=dict(ref, **alteration)))
        cells[0]["result"]["action"] = [2]
        with self.assertRaises(ValueError):
            checked_policy_conflict(q)

    def test_overlap_keeps_a_branch_on_which_no_core_is_cut(self):
        proof = dict(self.proof, goal=[3],
            enabled=[dict(state=i, actions=[[1], [2]] if i < 3 else []) for i in range(1, 6)],
            observations=[dict(state=i, labels=[label]) for i, label in enumerate("aabcd", 1)],
            transitions=[dict(state=i, action=[j], successors=children, reads=[], domain="proven",
                              complete=True, failed=False)
                         for i,j,children in ((1,1,[3]), (2,1,[3,4]), (1,2,[4]), (2,2,[3]))])
        core = [1, 2]
        cover = minimal_distinction_cover([[]], [core])
        failure = dict(status="conflict", core=core, cover=cover, deletion=[
            dict(state=i, other=[3-i], action=[3-i], rank=1) for i in core])
        groups = [dict(signature=[], members=core, result=failure)]
        ref = dict(version=1, status="unseparated", roots=core, columns=[], readable=[], groups=groups,
                   rounds=[dict(selected=[], groups=groups)], cover=cover)
        probes = [dict(state=i, other=3-i, action=[2], guaranteed=1, disjoint=True) for i in core]
        probes.append(dict(state=1, other=2, action=[1], guaranteed=0, disjoint=False))
        q = dict(proof=proof, conflict=failure, refinement=ref, columns=[], probes=probes)
        checked_policy_conflict(q)
        for broken in (probes[:-1], probes[::-1], [*probes[:-1], dict(probes[-1], guaranteed=1)]):
            with self.assertRaises(ValueError):
                checked_policy_conflict(dict(q, probes=broken))

    def test_revisited_belief_does_not_replay_the_first_command(self):
        from scripts.v14_control_qualification import checked_public_branches, policy_suffix
        from scripts.v14_public_validation import semantic_digest

        visible = dict(frame="symbol", shape=[1, 1], actions=[1, 2])
        label = semantic_digest(visible)
        first, second = [1, -1, -1], [2, -1, -1]
        steps = [dict(before=1, after=1, belief=[1], next_belief=[1], action=first, label=label,
                      rank=2, next_command=second, successor=dict(visible, level=0, next_action=dict(id=2), prepares=False)),
                 dict(before=1, after=2, belief=[1], next_belief=[2], action=second, label=label,
                      rank=1, next_command=None, successor=dict(visible, level=0, next_action=dict(id=1), prepares=True))]
        checked_public_branches(steps, dict(id=1), 0, 2)
        self.assertEqual(policy_suffix(steps, [1], second), steps[1:])
        steps[1]["label"] = "hidden"
        with self.assertRaises(ValueError):
            checked_public_branches(steps, dict(id=1), 0, 2)

    def test_future_probe_needs_the_whole_pair_after_every_public_answer(self):
        commands = [[1], [1], [2, 3], [2, 3], [], [], [4], [4]]
        relation = [(1,1,[3,7]), (2,1,[4,8]), (7,4,[3]), (8,4,[4]),
                    (3,2,[5]), (4,2,[6]), (3,3,[6]), (4,3,[5])]
        proof = dict(self.proof, states=list(range(1, 9)),
            enabled=[dict(state=i, actions=[[a] for a in actions]) for i, actions in enumerate(commands, 1)],
            observations=[dict(state=i, labels=[label]) for i, label in enumerate("aabbcdee", 1)],
            transitions=[dict(state=i, action=[a], successors=children, domain="proven", complete=True,
                              failed=False, reads=[]) for i, a, children in relation])
        expected = [dict(state=i, other=7-i, action=[i-1], targets=[5, 6], belief=[3, 4], rank=0,
                         preparation_rank=2) for i in (3, 4)]
        self.assertEqual(prepared_policy_probes(proof), expected)
        for index, change in [(3, dict(successors=[3])), (1, dict(successors=[4])),
                              (2, dict(complete=False)), (5, dict(failed=True))]:
            altered = deepcopy(proof)
            altered["transitions"][index].update(change)
            self.assertEqual(prepared_policy_probes(altered), [])
        proof["observations"][5]["labels"] = ["c"]
        self.assertEqual(prepared_policy_probes(proof), [])

    def test_future_binding_contrast_at_a_merged_public_state(self):
        proof = dict(self.proof, belief=[1], goal=[3], states=[1,2,3,4],
            enabled=[dict(state=i, actions=[[i]] if i < 3 else []) for i in range(1, 5)],
            observations=[dict(state=i, labels=[str(i)]) for i in range(1, 5)],
            transitions=[dict(state=i, action=[i], successors=succ, reads=[], domain="proven",
                              complete=True, failed=False) for i, succ in enumerate(([2], [3,4]), 1)])
        probe = dict(state=2, other=2, action=[2], targets=[3,4], belief=[2], rank=0, preparation_rank=1)
        failure = dict(status="needs_operation", core=[1])
        groups = [dict(signature=[], members=[1], result=failure)]
        ref = dict(version=1, status="needs_operation", roots=[1], columns=[], readable=[], groups=groups,
                   rounds=[dict(selected=[], groups=groups)], cover=minimal_distinction_cover([], []))
        q = dict(proof=proof, conflict=failure, refinement=ref, columns=[], probes=[], prepared=[probe])
        checked_policy_conflict(q)
        for changed in ([], [dict(probe, targets=[4,3])], [dict(probe, rank=1)], [dict(probe, preparation_rank=0)]):
            with self.assertRaises(ValueError):
                checked_policy_conflict(dict(q, prepared=changed))

    def test_incomplete_graph_preserves_a_single_complete_test(self):
        from scripts.v14_public_validation import pending_policy_contrasts, checked_open_policy_contrast
        from scripts.v14_public_windows import policy_conflict_counts
        proof = self.proof
        for row in proof["enabled"][:2]:
            row["actions"].append([6])
        proof["observations"][3]["labels"] = ["d"]
        proof["transitions"].pop()
        probe = dict(state=1, other=2, action=[1], rank=1, pending=True)
        query = dict(status="incomplete", probes=[probe], proof=proof, prepared=[])
        checked_open_policy_contrast(query)
        for patch in (dict(status="conflict"), dict(probes=[]), dict(probes=[dict(probe, rank=0)]),
                      dict(conflict={}), dict(proof=dict(proof, max_work=1))):
            with self.assertRaises(ValueError):
                checked_open_policy_contrast(dict(query, **patch))
        for change in (dict(complete=False), dict(failed=True), dict(domain="unknown_truth")):
            revised = deepcopy(proof)
            revised["transitions"][1].update(change)
            self.assertEqual(pending_policy_contrasts(revised), ([], []))

        proof["observations"][3]["labels"] = ["b"]
        self.assertEqual(pending_policy_contrasts(proof), ([], []))
        proof["states"].append(6)
        proof["enabled"][3]["actions"] = [[2]]
        proof["enabled"].append(dict(state=6, actions=[]))
        proof["observations"].append(dict(state=6, labels=["f"]))
        proof["transitions"].append(dict(proof["transitions"][2], state=4, successors=[6]))
        prepared = dict(state=3, other=4, action=[2], targets=[5,6], belief=[3,4], rank=0,
                        preparation_rank=1, pending=True)
        checked_open_policy_contrast(dict(query, probes=[], prepared=[prepared]))
        self.assertEqual(prepared_policy_probes(proof), [])
        checked = dict(open_problems=1, open_offered=1, open_selected=True, problems=0,
                       selected=True, offered=1, revised=True, reread=[])
        report = policy_conflict_counts([dict(audit=dict(policy_conflicts=checked))])
        self.assertEqual((report["problems"], report["selected"], report["revised"]), (0,0,0))
        self.assertEqual((report["open_problems"], report["open_selected"], report["open_revised"]), (1,1,1))
