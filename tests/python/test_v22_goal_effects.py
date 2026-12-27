"""Goal errors are scoped to a prospectively bound group, prefix and actual receipt."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import numpy as np

from scripts.v22_goal_effects import (GoalEffects, TASK_RATES, _rates, advance_path, composition_error,
                                       revision_paths)
from scripts.v22_goal_producers import independent_roles, joint_solutions, reconstructed_goals
from scripts.v22_goal_trials import compare_group, frozen_group, score_group, summarize_trials
from scripts.v22_health import identity
from scripts.v22_forks import read_arm
from tests.bench.v14_policy_evidence import observable_successor
from tests.bench.v22_object_closure import handoffs
from tests.python.test_v22_fork_review import prepare
from tests.python.test_v22_handoffs import fixture
from tests.python.test_v22_operational import FIXTURE


class ProducerTests(unittest.TestCase):
    def setUp(self):
        self.source = json.loads(FIXTURE.read_bytes())
        history = self.source["history"]
        for row in history:
            for k in ("prior", "after"):
                row[k] = np.asarray(row[k], dtype=np.uint8)
        self.history = {r["event"]: r for r in history}
        self.frame = np.asarray(self.source["frame"], dtype=np.uint8)
        self.report = self.source["report"]
        self.menu = self.report["stamp"]["menu"]
        offer = self.report["offers"][0]
        self.claim = dict(offer, kind="operational")
        self.reader = dict(source="operational", ready=True, operational_probe=offer)

    def assess(self, readers, claims):
        prior = dict(frame=[self.frame], available_actions=self.menu)
        return reconstructed_goals(self.report, self.history, prior, "u", "current", claims,
                                   dict(candidates=readers))

    def test_producer_before_filtering_and_opponent_independence(self):
        def evaluate():
            return independent_roles(list(self.history.values()), self.frame, self.menu, 1, 0)
        targets, commands = evaluate()
        self.assertEqual(set(commands[self.claim["target"]]), {(6, 4, 2), (6, 4, 3)})
        self.assertEqual(len(targets), 1)
        removed = self.history.pop("b")
        self.assertEqual(evaluate()[0], {})
        self.history["b"] = removed
        self.assertEqual(targets, evaluate()[0])

    def test_producer_omitted_while_another_survives(self):
        self.report["offers"].pop()
        rows, counts = self.assess([self.reader], [self.claim])
        self.assertEqual((counts["feasible_producers"], counts["recalled_producers"]), (2, 1))
        self.assertEqual(rows[0]["first_missing"], [6, 4, 3])
        self.assertEqual(rows[0]["error"], "producer")
        self.assertEqual(counts["adopted"], 0)

    def test_no_producer_does_not_erase_opportunity(self):
        self.report.update(offers=[], programs=[])
        self.report.pop("joint")
        rows, counts = self.assess([], [])
        self.assertEqual((counts["erroneous_exclusions"], counts["admitted_goals"]), (2, 0))
        self.assertEqual(rows[0]["error"], "producer")

    def test_recall_is_not_use_or_dispatch(self):
        for readers, claims, read, adopted in (([], [], 0, 0), ([self.reader], [], 1, 0),
                                                ([self.reader], [self.claim], 1, 1), ([], [self.claim], 0, 0)):
            rows, counts = self.assess(readers, claims)
            self.assertEqual((counts["recalled_producers"], counts["solvable"]), (2, 1))
            self.assertEqual((rows[0]["read"], counts["adopted"]), (read, adopted))
            if claims and not readers:
                self.assertEqual(rows[0]["error"], "issue_rewrite")

    def test_future_event_rejected(self):
        self.report["events"].append("current")
        with self.assertRaisesRegex(ValueError, "future"):
            self.assess([], [])

    def test_two_writes_and_a_hold_require_one_common_command(self):
        a, b, c = (1, -1, -1), (2, -1, -1), (3, -1, -1)
        whole = [(0, 0, 1, 2), (1, 0, 1, 2), (2, 0, 1, 1)]
        targets = {"whole": whole, "block_a": [(0, 0, 1, 1)], "block_b": [(2, 0, 1, 3)]}
        writers = {"whole": {a, b}, "block_a": {a}, "block_b": {b}}
        self.assertFalse(joint_solutions(targets, writers)["whole"])
        writers["whole"].add(c)
        self.assertEqual(joint_solutions(targets, writers)["whole"], {c})
        writers["whole"].remove(c)
        self.assertFalse(joint_solutions(targets, writers)["whole"])
        writers.pop("block_b")
        self.assertEqual(joint_solutions(targets, writers)["whole"], {b})


class WholeCommandTests(unittest.TestCase):
    def setUp(self):
        self.before = np.array([[1, 1, 1]], dtype=np.uint8)
        goals = [[0, 0, 1, 2], [1, 0, 1, 2]]
        self.command = [1, -1, -1]
        claims = [dict(command=self.command, target=identity([g]), targets=[g], supplier=str(i))
                  for i, g in enumerate([*goals, goals[0]])]
        self.ticket = dict(operational=dict(claims=claims), forecast=dict(quotient=dict(held=[[2, 0]])),
                           generation=dict(programs=dict(bindings=[]),
                                           ordered=dict(windows=[[[0, 0, 1, 2]], [[1, 0, 1, 2]]])))
        self.group = frozen_group(self.ticket, self.before, self.command)
        self.frames = [[[2, 1, 1]], [[2, 2, 1]]]

    def test_all_suppliers_but_one_payment_and_each_member_once(self):
        self.assertEqual(len(self.group["suppliers"]), 3)
        self.assertEqual(len(self.group["targets"]), 3)
        score = score_group(self.group, self.before, self.frames)
        self.assertEqual((score["hits"], score["held"], score["hit"]), (3, 1, True))
        self.ticket["operational"]["claims"].reverse()
        self.assertEqual(frozen_group(self.ticket, self.before, self.command), self.group)

    def test_hold_lost_after_combination(self):
        issued = {(0, 0, 1, 2), (1, 0, 1, 2)}
        overwritten = issued | {(2, 0, 1, 0)}
        output = dict(members=overwritten, registered=issued, final=issued)
        failure = composition_error(self.group, output)
        self.assertEqual((failure["stage"], failure["point"]), ("composition", [2, 0]))
        output.update(members=issued, registered=overwritten)
        self.assertEqual(composition_error(self.group, output)["stage"], "issue_rewrite")
        score = score_group(self.group, self.before, [self.frames[0], [[2, 2, 0]]])
        self.assertEqual(score["first_wrong"]["kind"], "hold")
        self.assertEqual(score["hits"], 2)
        self.assertFalse(score["hit"])

    def test_right_endpoint_wrong_order_no_process_credit(self):
        score = score_group(self.group, self.before, [[[1, 2, 1]], self.frames[-1]])
        self.assertTrue(score["endpoint"])
        self.assertFalse(score["hit"])
        self.assertEqual(score["first_phase_error"], 1)
        self.assertIsNone(score_group(dict(self.group, process=[]), self.before, self.frames)["process"])

    def test_swapped_command_or_conflicting_hold(self):
        with self.assertRaisesRegex(ValueError, "changed"):
            frozen_group(self.ticket, self.before, [2, -1, -1])
        self.ticket["forecast"]["quotient"]["held"].append([1, 0])
        with self.assertRaisesRegex(ValueError, "hold"):
            frozen_group(self.ticket, self.before, self.command)

    def trial(self, alternative, *, reused=False, mismatch=False):
        selected = dict(frame=self.frames)
        replies = dict(selected=selected, alternative=dict(frame=alternative))
        labels = {key: dict(status="aligned", guid=key, card="same" if reused else key, receipt=identity(r))
                  for key, r in replies.items()}
        return compare_group(self.group, self.before, labels, replies, {} if mismatch else selected)

    def test_paired_outcomes_group_and_process(self):
        self.assertEqual(self.trial(self.frames)["verdict"], "both")
        self.assertEqual(self.trial(self.frames[-1:])["verdict"], "selected_only")
        self.assertEqual(self.trial([[[2, 2, 3]]])["verdict"], "selected_only")
        self.assertEqual(self.trial(self.frames, mismatch=True)["verdict"], "incomparable")
        with self.assertRaisesRegex(ValueError, "reused"):
            self.trial(self.frames, reused=True)

    def test_deduplicate_early_events_and_exclude_same_command(self):
        case = dict(prefix="p", event="e", command=self.command, alternative=[2, -1, -1], obligation="o",
                    early=True, verdict="both", suppliers=["a", "b", "c"])
        summary = summarize_trials([case])
        self.assertEqual((summary["pairs"], summary["unique_events"], summary["net_gain"]["rate"]), (1, 0, 0))
        self.assertEqual(summarize_trials([dict(case, verdict="alternative_only")])["net_gain"]["rate"], -1)
        self.assertIsNone(summarize_trials([dict(case, early=False)])["net_gain"]["rate"])
        for cases in ([case, deepcopy(case)], [dict(case, alternative=self.command)],
                      [case, dict(case, alternative=[4, -1, -1])]):
            with self.assertRaises(ValueError):
                summarize_trials(cases)

    def test_read_actual_wire_with_exchanged_prefix(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            report, items, history, _ = prepare(root)
            evidence, replies = {}, {}
            for side in ("selected", "alternative"):
                evidence[side], replies[side] = read_arm("example", history[:1], items[0][side],
                                                          root/side/"0.jsonl.gz", report["seal"])
            before = np.array(history[0]["response"]["frame"][-1])
            group = dict(targets=[[0, 0, 4, 9], [1, 1, 8, 8]], process=[])
            self.assertEqual(compare_group(group, before, evidence, replies,
                                           history[1]["response"])["verdict"], "neither")
            with self.assertRaisesRegex(ValueError, "crossed"):
                compare_group(group, before, evidence, dict(replies, selected=replies["alternative"]),
                              history[1]["response"])


class DistinctionsAndRepair(unittest.TestCase):
    def test_shared_preparation_is_not_an_experiment_result(self):
        start = dict(frame=[[[1]]], available_actions=[1, 2])
        moved = dict(frame=[[[2]]], available_actions=[1, 2])
        different_menu = dict(moved, available_actions=[1])
        a, b = (identity(observable_successor(o)) for o in (moved, different_menu))
        command = [1, -1, -1]
        future = dict(steps=[dict(action=command, left_output=[a], right_output=[x]) for x in (a, b)])

        def run(index, data=moved, prior=start, issued=command, signed=True, continuous=True):
            return advance_path(future, index, prior, issued, data, signed=signed, continuous=continuous)

        self.assertEqual(run(0)["status"], "preparing")
        self.assertFalse(run(0)["executed"])
        self.assertFalse(run(0)["reachable"])
        self.assertEqual(run(1, different_menu)["survivors"], ["right"])
        self.assertEqual(run(1, start)["status"], "all_refuted")
        self.assertEqual(run(1, continuous=False)["status"], "boundary")
        self.assertEqual(run(1, signed=False)["status"], "missing_reader")
        self.assertEqual(run(1, issued=[2, -1, -1])["status"], "not_issued")
        self.assertFalse(run(1, prior=dict(start, available_actions=[2]))["reachable"])

    def test_changed_program_needs_another_disjoint_group_and_new_position(self):
        ledger = fixture()
        report = handoffs("g", ledger)
        old, child = ledger.uses
        old.update(law="old")
        child.update(law="new")
        groups = {str(i): str(i) for i in range(1, 8)}
        answers = {k: dict(hit=True, relative_obligation="same") for k in ("6", "7")}

        def review():
            return revision_paths(ledger, report, answers, groups)[0]

        self.assertFalse(review()["independent"])
        later = dict(child, event="7", step=7, origin=[9, 0], supplier="new")
        ledger.uses.append(later)
        self.assertTrue(review()["result"])
        for key, value in (("origin", old["origin"]), ("program", "other"), ("segment", 2)):
            prior = later[key]
            later[key] = value
            self.assertFalse(review()["independent"])
            later[key] = prior
        for token in ("6", "3", "2", None):
            groups["7"] = token
            self.assertFalse(review()["independent"])
        groups["7"] = "7"
        answers["7"]["relative_obligation"] = "another"
        self.assertFalse(review()["independent"])
        answers["7"] = dict(hit=False, relative_obligation="same")
        self.assertEqual(review()["reason"], "reopened")

    def test_no_opportunity_keeps_every_rate_unknown(self):
        for task in TASK_RATES:
            self.assertTrue(all(v["rate"] is None for v in _rates(task, Counter()).values()))

    def test_reset_censors_paths_and_duplicate_cannot_advance(self):
        audit = GoalEffects(None, 5)
        ledger = SimpleNamespace(reset=[{"event": "reset"}], prefix="next", rows=[], uses=[])
        audit.distinctions.pending = {"problem": "old"}
        reset = dict(action={"id": 0}, completion="confirmed", event_id="reset")
        audit.check(reset, None, None, None, {"game_id": "g"}, ledger)
        with self.assertRaisesRegex(ValueError, "repeated"):
            audit.check(reset, None, None, None, {"game_id": "g"}, ledger)
        report = audit.finish(dict(actions=0, game="g", last_prefix="next"))
        self.assertEqual(report["tasks"]["26"]["counts"]["reset_truncated"], 1)
        self.assertEqual(json.loads(json.dumps(report)), report)
        with self.assertRaises(ValueError):
            audit.finish(dict(actions=1, game="g", last_prefix="next"))


class SealedIntervention(unittest.TestCase):
    def test_entire_pair_keeps_holds_and_rereads_original(self):
        import gzip
        from hashlib import sha256

        from scripts.v22_forks import fixtures, outcomes
        from scripts.v22_goal_effects import review_interventions
        from scripts.v22_receipts import make_pairs

        with TemporaryDirectory() as d:
            root = Path(d)
            report, _, history, _ = prepare(root)
            public = root/"public"
            (public/"decisions").mkdir(parents=True)
            targets = [[0, 0, 4, 9]]
            command = [1, -1, -1]
            claim = dict(kind="adjacent", targets=targets, supplier="a", command=command, target=identity(targets))
            ticket = dict(adopted=True, operational=dict(primary=None, claims=[claim]), route=dict(baseline=[5, -1, -1]),
                          forecast=dict(quotient=dict(held=[[1, 1]])),
                          generation=dict(programs=dict(bindings=[]), ordered=dict(windows=[])))
            decision = dict(command_id="c2", action=dict(id=1), before_ref="reset", task_arbitration={},
                            adjacent_effect=ticket)
            payload = json.dumps(decision).encode()
            digest = sha256(payload).hexdigest()
            original = public/"decisions"/"c2.json"
            original.write_bytes(payload)
            history[1].update(event="paid", decision=digest)
            plans = make_pairs(decision, history[0]["response"], 1, "p")
            for plan in plans:
                plan.update(command="c2", decision_sha256=digest)
            items = list(fixtures("example", history, plans))
            scheduled = json.dumps(items).encode()
            (root/"scheduled.json").write_bytes(scheduled)
            seal = sha256(scheduled).hexdigest()
            evidence, replies = {}, {}
            for side in ("selected", "alternative"):
                path = root/side/"0.jsonl.gz"
                with gzip.open(path, "rt") as source:
                    payload = source.read().replace(report["seal"], seal)
                with gzip.open(path, "wt") as sink:
                    sink.write(payload)
                evidence[side], replies[side] = read_arm("example", history[:1], items[0][side], path, seal)
            report.update(seal=seal, arms=[dict(index=0, evidence=evidence, selected_reproduced=True)],
                          cases=outcomes(items[0], evidence, replies))
            row = dict(step=1, command="c2", event="paid", prefix="p", action=command, decision=digest,
                       before="reset", opportunities={}, payments=[])
            ledger = SimpleNamespace(rows=[row], pairs=plans, uses=[])

            def audit():
                return review_interventions(root, public, "example", ledger, report,
                                            dict(game="example", chains=[]), history)

            result = audit()
            self.assertEqual(result["all_outcomes"], {"neither": 1})
            self.assertEqual(result["trials"][0]["members"], 2)
            self.assertIsNone(result["selected_only"]["rate"])
            self.assertEqual(json.loads(json.dumps(result)), result)
            original.write_bytes(original.read_bytes()+b" ")
            with self.assertRaisesRegex(ValueError, "unsealed"):
                audit()

    def test_revision_and_reader_do_not_automatically_mean_reselection(self):
        monitor = GoalEffects(None, 5)
        read = dict(version="r", scope="p", source="first", unit="o", action=dict(id=2),
                    issued_at="published", model=dict(version="v"))
        use = dict(read, event="issued", response_blob="blob", consumer="read", question="q", result="supported")
        monitor.interpretations["r"] = dict(origin="published", segment=1, question="other", scope="p",
                                             survivors=["v"], source="first", version="r", unit="o")
        arb = dict(choice=dict(question="other"), served=["q"], baseline=dict(action=dict(id=1)))
        decision = dict(question_contracts=[dict(question="q", action_object_read=read)], task_arbitration=arb)
        trial = dict(consumer="read", source_outside=False, result="supported", missing=False, group="a")
        unit = dict(interpretation_uses=[use], source=dict(event="issued"), stability=dict(rows=[trial]),
                    revisions=[])

        def followup():
            return monitor._followups([], decision, dict(event_id="issued", action=dict(id=2), response_blob="blob"),
                                      dict(action_object_unit=unit), dict(event="issued", segment=1))[0]

        self.assertFalse(followup()["independent"])
        trial["source_outside"] = True
        self.assertFalse(followup()["reselected"])
        arb["choice"]["question"] = "q"
        self.assertTrue(followup()["reselected"])
        self.assertFalse(followup()["reselected"])
        use["response_blob"] = "changed"
        with self.assertRaisesRegex(ValueError, "changed phase reuse"):
            followup()
