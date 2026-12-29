"""原件审计破坏试验，不导入求解器或学习端清单。"""

import unittest
import numpy as np
from copy import deepcopy
from hashlib import sha256

from scripts.v22_generated_reads import GeneratedReadAudit, Prefix, original, validate_conditions, read_factor
from scripts.v22_operational import digest


def first_public():
    event = dict(before_ref="e0", event_id="e1", action={"id": 1})
    prior = dict(frame=[[[1, 1, 1], [0, 0, 0]]], available_actions=[1, 2])
    data = dict(frame=[[[2, 2, 3], [0, 0, 0]], [[2, 2, 1], [0, 0, 0]]])
    issue = dict(version=1, status="no_samples", anchor="e0", before="e0", command=[1, -1, -1], extent=[2, 3],
                 image=sha256(bytes((1, 0, 1, 0, 1, 0))).hexdigest(), reads=["e0"], rows=[], phases=[], repairs=[],
                 trials=[], dropped=[], untouched=6, feedback=dict(process=[], use=[]), order=dict(ports=[], edges=[]))
    issue["seal"] = digest(issue)
    decision = dict(generated_reads=issue, generated_read_version=1, adjacent_effect={"version": 57})
    result = dict(status="settled", event="e1", source=issue["seal"], repairs=[], uses=[], failures=[],
                  omissions=[[2, 0, 1, 3, 1]], candidates=[dict(members=[[0, 0], [1, 0]], word=[[1, 1, 2]],
                                                           trace=dict(colors=[1, 2], phases=[1], start=1,
                                                                      stop=2, occurrences=2),
                                                           identity=False, control=False)],
                  trials=[], waiting=0, dropped=[], feedback=dict(processed=[], received=[], reused=[], waiting=0))
    return dict(event=event, decision=decision, check=dict(generated_reads=result), prior=prior, data=data,
                boundary="continuous")


class GeneratedReadTests(unittest.TestCase):
    def test_unknown_history_order_and_member_identity(self):
        audit = GeneratedReadAudit()
        src = first_public()
        report = audit.verify(**src)
        self.assertEqual(audit.predictions, ([1, 1, 1, 0, 0, 0], [1, 1, 1, 0, 0, 0]))
        self.assertEqual(report["counts"]["candidates"], 1)
        self.assertEqual(report["counts"]["omissions"], 1)
        evidence = report["window_loss"]
        self.assertEqual(evidence["event"], "e1")
        self.assertEqual(evidence["hidden"], dict(point=[2, 0], phase=1, prior=1, observed=3, endpoint=1))
        self.assertIsNone(evidence["pair"])
        self.assertFalse(evidence["equal_frames"])
        self.assertEqual(report["counts"]["uses"], 0)
        self.assertEqual(report["counts"]["no_samples"], 1)
        self.assertRaises(ValueError, audit.verify, **src)

    def test_reseal_cannot_grant_extra_authority(self):
        for key, replacement in (("command", [2, -1, -1]), ("reads", ["e1"]), ("untouched", 5), ("status", "frozen")):
            src = first_public()
            plan = src["decision"]["generated_reads"]
            plan[key] = replacement
            del plan["seal"]
            plan["seal"] = digest(plan)
            src["check"]["generated_reads"]["source"] = plan["seal"]
            self.assertRaises(ValueError, GeneratedReadAudit().verify, **src)
        for action in ("control", "identity", "member", "word", "omission", "lost", "boundary"):
            src = first_public()
            result = src["check"]["generated_reads"]
            candidate = result["candidates"][0]
            if action in ("control", "identity"):
                candidate[action] = True
            if action == "member":
                candidate["members"][1][0] = 2
            if action == "word":
                candidate["word"][0][0] = 2
            if action == "omission":
                result["omissions"].clear()
            if action == "lost":
                del src["decision"]["generated_reads"]
                del src["check"]["generated_reads"]
            if action == "boundary":
                src["boundary"] = "level_boundary"
            self.assertRaises(ValueError, GeneratedReadAudit().verify, **src)

    def test_alternatives_and_missing_observations(self):
        self.assertEqual(read_factor([0, 0, 1], [5, 6, 6])["witness"], [1, 2])
        self.assertEqual(read_factor([0, -1, 1], [5, 6, 6])["status"], "partial")
        self.assertEqual(read_factor([0, 1, 2], [5, 5, 6])["status"], "factor")
        # One common singleton or two independent guards can reject both counterexamples.
        case = dict(status="complete", keys=[[1], [2, 3]], witnesses=[[[1, 2]], [[2, 2], [3, 3]]],
                    rows=[2, 3], missing=[], cursor=None)
        bad = {2: {1, 2}, 3: {1, 3}}
        validate_conditions(case, bad)
        factored = dict(case, status="factored", clauses=[[1, 2], [1, 3]])
        validate_conditions(factored, bad)
        self.assertRaises(ValueError, validate_conditions, dict(factored, clauses=[[1]]), bad)
        for key, value in (("keys", [[1]]), ("keys", [[1], [1, 2]]), ("rows", [2]),
                           ("witnesses", [[[1, 2]], [[2, 3], [3, 2]]])):
            broken = deepcopy(case)
            broken[key] = value
            self.assertRaises(ValueError, validate_conditions, broken, bad)

    def test_dropping_phase_or_member_restores_an_actual_ambiguity(self):
        from scripts.v22_generated_reads import window_loss
        event = dict(event_id="current", before_ref="prior")
        frame = np.array([4, 4, 4, 1], dtype=np.uint8)
        path = [np.array([6, 6, 2, 1], dtype=np.uint8), frame]
        row = original(event, [1, -1, -1], frame, path)
        kept = window_loss(row, 2)
        self.assertEqual(kept["event"], "current")
        self.assertTrue(kept["equal_frames"])
        self.assertEqual(kept["pair"], dict(points=[[0, 0], [0, 1]], phase=1, prior=4,
                                             observed=[6, 2], endpoint=4))
        self.assertIsNone(window_loss(original(event, [1, -1, -1], frame, [frame]), 2))

    def test_no_circuit_for_isolated_or_boundary(self):
        src = first_public()
        src["event"]["action"]["id"] = 7
        src.update(decision={}, check={}, boundary="isolated")
        self.assertIsNone(GeneratedReadAudit().verify(**src))
        src = first_public()
        src["boundary"] = "terminal"
        src["check"]["generated_reads"].update(status="terminal", omissions=[], candidates=[])
        audited = GeneratedReadAudit().verify(**src)
        self.assertEqual(audited["counts"]["boundary"], 1)


    def test_retraction_recomputes_paths_and_preserves_tied_order(self):
        samples = []
        before = np.array([1, 1], dtype=np.uint8)
        for i, cmd in enumerate([1, 2, 1, 2]):
            after = np.array([3-cmd, 3-cmd], dtype=np.uint8)
            event = dict(event_id=f"e{i+1}", before_ref=f"e{i}")
            samples.append(original(event, [cmd, -1, -1], before, [after]))
            before = after
        prefix = Prefix(samples, before[None, :], [1, -1, -1])
        sites, values = next(prefix.groups())
        other = prefix.with_command([2, -1, -1])
        self.assertEqual(other.query(values)[2], [1, 3])
        self.assertEqual(prefix.query(values)[2], [0, 2])
        self.assertIs(prefix.port_groups, other.port_groups)
        self.assertEqual(list(other.groups(focus={1})), [(sites, values)])
        self.assertEqual(list(other.groups(focus={3})), [])
        self.assertEqual(list(other.groups(focus=set())), [])
        self.assertEqual(prefix.with_command([2, -1, -1]).query(values)[2], [1, 3])
        self.assertNotEqual(prefix.column((0, 0))[-1], other.column((0, 0))[-1])
        retired = []
        for k in range(3):
            q, repairs, dropped = prefix.rebound_query(values, sites, retired)
            self.assertEqual(dropped, retired)
            self.assertEqual(q[0], "known")
            self.assertEqual(q[1][0][:2], [0, k])
            self.assertEqual(q[2], [0, 2])
            self.assertEqual(q[3][0][-1], [(0, t) for t in range(k, 3)])
            self.assertEqual(len(repairs), 1)
            retired.append(repairs[0]["id"])
        q, repairs, dropped = prefix.rebound_query(values, sites, retired)
        self.assertEqual(dropped, retired)
        self.assertEqual(q, ("withdrawn", [], [0, 1, 2, 3], [], [1, 2]))
        self.assertFalse(repairs)
        # The reference query is separately qualified and still reads the command.
        self.assertEqual(prefix.query(values, control=True)[1][0][:2], [0, 0])

    def test_partitions_match_explicit_pairs_with_unknowns(self):
        from scripts.v22_generated_reads import partition, collisions
        rng = np.random.default_rng(96123)
        for n in [1, 5, 65, 141]:
            for _ in range(5):
                values = list(rng.integers(0, 5, n))
                signals = list(rng.integers(-1, 5, n))
                mask = sum(1 << i for i, k in enumerate(signals) if k >= 0)
                outputs = partition(values)
                total = collisions(mask, outputs)
                remaining = sum(collisions(mask & m, outputs) for m in partition(signals))
                pairs = [(i, j) for i in range(n) for j in range(i) if values[i] != values[j]
                         and min(signals[i], signals[j]) >= 0]
                self.assertEqual(total, len(pairs))
                self.assertEqual(total-remaining, sum(signals[i] != signals[j] for i, j in pairs))

    def test_unnamed_arms_without_selected_members(self):
        from scripts.v22_reader_branches import original_panel, charts, proposals, measure
        panel = original_panel()
        program = charts(panel)
        self.assertEqual(len(panel["arms"]), 22)
        self.assertEqual(len(program["charts"]), 2)
        self.assertEqual({chart["shape"][0][-1] for chart in program["charts"]}, {1, 5})
        # Regression only. No reward for measuring a training arm.
        binding = dict(frame=panel["frame"], menu=[6], commands=[a["command"] for a in panel["arms"]])
        rows = proposals(program, binding)
        replies = {tuple(a["command"]): a["frames"][-1] for a in panel["arms"]}
        measured = measure([rows], replies)
        self.assertGreater(measured["compared"], 0)
        self.assertEqual(measured["refuted"], 0)
        self.assertEqual(measured["new"], measured["compared"]-44)
        broken = deepcopy(panel)
        broken["arms"][0]["command"] = [7, -1, -1]
        self.assertRaises(ValueError, charts, broken)
        del replies[tuple(panel["arms"][0]["command"])]
        self.assertRaises(ValueError, measure, [rows], replies)


if __name__ == "__main__":
    unittest.main()
