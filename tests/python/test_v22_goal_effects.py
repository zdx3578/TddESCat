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


class ProjectedExperiments(unittest.TestCase):
    def setUp(self):
        self.before = dict(frame=[[[1]]], available_actions=[1, 2])
        self.after = dict(frame=[[[2]]], available_actions=[1], state="NOT_FINISHED")
        start = observable_successor(self.before)
        self.expected = observable_successor(self.after)
        self.other = dict(self.expected, actions=[1, 2])
        self.rows = [dict(state=i, complete=True, domain="proven", before=start["frame"], source_shape=start["shape"],
                          source_actions=start["actions"], source_history_version=None, history=[0],
                          successors=[result]) for i, result in enumerate([self.expected, self.other], 1)]
        self.event = dict(event_id="paid", before_ref="reset", action=dict(id=1))
        self.note = dict(question="successor", operation="test_control_abstraction", phase="intervention",
                         command=[1, -1, -1], observable_successor_version=1, comparisons=self.rows)
        self.marker = dict(question="successor", digest=None, origin=None, node=None, phase="intervention")
        self.proposal = dict(reason="experimental", projected_distinction=self.marker, question="consumer",
                             ready=True, action=dict(id=1), before_ref="reset")
        self.contracts = [deepcopy(self.proposal)]
        self.arb = dict(candidates=[self.proposal], served=["consumer"])
        self.decision = dict(task_arbitration=self.arb, policy=self.note, question_contracts=self.contracts)
        self.feedback = dict(question="successor", event="paid", after=self.expected["frame"], successor=self.expected,
                             comparisons=self.rows, command=self.note["command"], verdicts=["compatible", "counterexample"])

    def evaluate(self, continuous=True):
        from scripts.v22_goal_effects import Distinctions

        monitor = Distinctions()
        return monitor.check(self.decision, self.event, dict(abstraction_feedback=self.feedback),
                             self.before, self.after, continuous)[0]

    def test_same_pixels_different_menu_distinguishes_a_direct_successor(self):
        result = self.evaluate()
        self.assertEqual((result["status"], result["survivors"], result["executed"]), ("distinguished", [1], True))
        self.feedback["verdicts"].reverse()
        with self.assertRaisesRegex(ValueError, "verdict"):
            self.evaluate()
        self.assertEqual(self.evaluate(False)["status"], "boundary")

    def test_shared_answer_all_refuted_and_unknown_history(self):
        self.rows[1]["successors"].append(self.expected)
        self.feedback["verdicts"][1] = "compatible"
        self.assertEqual(self.evaluate()["status"], "same_answer")
        self.rows[0]["successors"] = [dict(self.expected, actions=[1, 2, 3])]
        self.rows[1]["successors"].pop()
        self.feedback["verdicts"] = ["counterexample"]*2
        self.assertEqual(self.evaluate()["status"], "all_refuted")
        self.rows[0]["history"] = [2]
        self.feedback["verdicts"] = ["unknown"]*2
        self.assertEqual(self.evaluate()["status"], "unread")

    def test_reachable_but_not_selected_or_available(self):
        self.contracts.clear()
        self.assertEqual(self.evaluate()["status"], "missing_reader")
        self.event["action"] = dict(id=2)
        result = self.evaluate()
        self.assertEqual((result["reachable"], result["executed"], result["status"]), (True, False, "not_issued"))
        self.before["available_actions"] = [2]
        self.assertFalse(self.evaluate()["reachable"])
        self.assertEqual(self.evaluate()["status"], "menu_changed")

    def test_changed_scope_and_wrong_event_cannot_supply_a_reader(self):
        self.contracts[0]["projected_distinction"]["question"] = "other"
        with self.assertRaisesRegex(ValueError, "scope"):
            self.evaluate()
        self.contracts[0] = deepcopy(self.proposal)
        self.feedback["event"] = "borrowed"
        with self.assertRaisesRegex(ValueError, "consumer"):
            self.evaluate()

    def test_abandoned_delayed_suffix_only_counts_when_menu_is_still_legal(self):
        from scripts.v22_goal_effects import Distinctions

        def abandoned():
            monitor = Distinctions()
            monitor.pending = dict(problem="goal", origin="old", definition="future", last="reset", index=1,
                                   future=dict(steps=[{}, dict(action=[2, -1, -1])]))
            decision = dict(question_contracts=[], task_arbitration=dict(candidates=[]))
            return monitor.check(decision, self.event, {}, self.before, self.after, True)[0]

        self.assertEqual(abandoned()["status"], "not_issued")
        self.assertTrue(abandoned()["reachable"])
        self.before["available_actions"] = [1]
        self.assertEqual(abandoned()["status"], "menu_changed")
        self.assertFalse(abandoned()["reachable"])

    def test_joint_probe_checks_the_same_point_in_the_same_command(self):
        self.note.update(operation="test_joint_interface", point=[0, 0], competing_values=[2, 3, 4])
        self.marker.update(digest="definition", origin="prior", node=2)
        self.contracts[0] = deepcopy(self.proposal)
        self.feedback["verdicts"] = ["compatible", "counterexample", "counterexample"]
        self.assertEqual(self.evaluate()["survivors"], [2])
        self.note["point"] = [1, 0]
        self.feedback["verdicts"] = ["unknown"]*3
        self.assertEqual(self.evaluate()["status"], "unread")

    def test_delayed_terminal_is_counted_once_with_a_real_predecessor(self):
        from scripts.v22_goal_effects import Distinctions

        started = identity(observable_successor(self.before))
        command = [1, -1, -1]
        steps = [dict(action=command, left=i, right=i+1, left_output=[a], right_output=[b],
                      left_reads=["src"], right_reads=["src"], left_successor=i+2, right_successor=i+3)
                 for i, a, b in ((1, started, started), (3, identity(self.expected), identity(self.other)))]
        future = dict(steps=steps, reads=["src"], versions=dict(src="src"), qualification="declared_model",
                      distinction=dict(kind="output", label=command, left=steps[-1]["left_output"],
                                       right=steps[-1]["right_output"]))
        proof = dict(delayed=dict(future=future, readout="final_frame_shape_and_menu"),
                     nodes=[dict(id=1, rank=1), dict(id=2, rank=0)])
        self.note.update(phase="preparation", preparation=proof)
        self.marker.update(digest=identity(proof), phase="preparation", node=1, previous=None)
        self.contracts[0] = deepcopy(self.proposal)
        monitor = Distinctions()
        first_check = dict(abstraction_feedback=dict(event="paid", node=1, preparation_sha256=identity(proof),
                                                     next_node=2))
        first = monitor.check(self.decision, self.event, first_check, self.before, self.before, True)
        self.assertEqual([r["status"] for r in first], ["preparing"])
        self.assertFalse(first[0]["executed"])
        self.note.pop("preparation")
        self.note["phase"] = "intervention"
        self.marker.update(phase="intervention", previous="paid", origin="paid", node=2)
        self.event.update(event_id="end", before_ref="paid")
        self.proposal.update(before_ref="paid")
        self.contracts[0] = deepcopy(self.proposal)
        for source in self.rows:
            source["history"] = [1]
        self.feedback.update(event="end")
        final_check = dict(abstraction_feedback=self.feedback)
        last = monitor.check(self.decision, self.event, final_check, self.before, self.after, True)
        self.assertEqual([r["status"] for r in last], ["distinguished"])
        self.assertTrue(last[0]["executed"])
        self.assertIsNone(monitor.pending)
