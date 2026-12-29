"""跨模块的离线凭据必须有可核后果，不将同时出现当作依赖。"""

from copy import deepcopy
from unittest import TestCase

from scripts.v22_blind_reads import Measurements, resolution
from scripts.v22_blind_evidence import payment_stamp, fingerprint


def step(n=1):
    return dict(step=n, event=f"e{n}", before=f"e{n-1}", action=[1, -1, -1], boundary="continuous",
                command=f"c{n}", prefix=f"p{n}", decision=f"d{n}")


def reader():
    item = dict(event="e2", before="e1", sources=["e0", "e1"], status="settled", definition="program",
                selected=1, needed=[2, 9], outcomes=[1, 1, 3], missing=[0, 0], errors=[4, 4, 4],
                comparisons=4, alternatives=[1, 2], changed=True,
                revision=dict(status="reused", definition="program", positions=9))
    item["uses"] = [dict(id=f"u{i}", definition="program", binding="same", reader=name, reads=n,
                         status="supported", slot=i)
                    for i, (name, n) in enumerate((("relative", 2), ("joint", 9)), 1)]
    return item


class Consumers(TestCase):
    def test_reading_only_disagreement_loses_a_real_outcome(self):
        ledger = Measurements()
        ledger.consume("g", step())
        ledger.consume("g", dict(step(2), capability=reader()))
        self.assertEqual(ledger.totals["missed_joint_lower_bound"], 3)
        self.assertEqual(resolution(ledger.dependencies, ("消费用途", "签名与语法"))["status"], "equivalent")
        self.assertEqual(resolution(ledger.dependencies, ("消费用途", "数据依赖"))["status"], "equivalent")
        for key, value in (("errors", [4, 5, 4]), ("needed", [1, 9]), ("sources", ["e2"]), ("selected", 0)):
            bad = Measurements()
            bad.consume("g", step())
            self.assertRaises(ValueError, bad.consume, "g", dict(step(2), capability=dict(reader(), **{key: value})))

    def test_real_action_requires_a_frozen_comparison(self):
        ledger = Measurements()
        route = dict(event="e1", before="e0", without=[2, -1, -1], selected=[1, -1, -1],
                     experiments=1, plans=1, served=True, changed=True, kind="experiment", checks=1, matched=0,
                     unread=0, damage=1, outside=0, error=1, progress=0, boundary="continuous")
        ledger.consume("g", dict(step(), generated_route=route))
        self.assertEqual(resolution(ledger.dependencies, ("备选生成", "决策影响"))["status"], "equivalent")
        self.assertEqual(ledger.totals["route_damage"], 1)
        for bad in (dict(route, selected=route["without"]), dict(route, before="later"), dict(route, matched=2)):
            self.assertRaises(ValueError, Measurements().consume, "g", dict(step(), generated_route=bad))

    def test_only_sufficient_axis_families_can_support_a_dependency(self):
        ledger = Measurements()
        rows = [step(k) for k in (1, 2, 3)]
        for row in rows:
            ledger.consume("g", row)
        key = fingerprint(["p", ["e1", "e2"]])
        proof = dict(goal_offsets=fingerprint([[0, 0, 2]]), version="p", support=["e1", "e2"], goal_size=1, causal_authority=False,
                     readings=dict(command=dict(status="separated", comparable=2, unknown=0,
                                               witness=dict(left=["e1", [0, 0]], right=["e2", [0, 0]],
                                                            left_answer=1, right_answer=2))), binding_witnesses=[])
        use = dict(step=3, event="e3", action=[1, -1, -1], program="p", origin=[0, 0], group="o",
                   supplier="s", question="q", members=[[0, 0, 2]], goals=[[0, 0, 2, 3]],
                   observed=[3], positive=True, negative=False, source_atoms=[["e1", [0, 0]], ["e2", [0, 0]]],
                   primary=True, changed=True, hit=True, fixed_target=key, readings=["command"],
                   alternatives=[], next_consumption=None)
        rows[-1]["payments"] = [payment_stamp(rows[-1], use)]
        ledger.evidence.objects("g", rows, [use], {key: proof}, None, None)
        self.assertEqual(ledger.totals["object_deletion_required"], 1)
        other = Measurements()
        duplicate = dict(use, axis_agreement=1, alternatives=[["command"], ["offsets"]])
        proof["axis_deletions"] = [dict(axes=["command"], readings=proof["readings"]),
                                   dict(axes=["offsets"], readings=dict(offsets=proof["readings"]["command"]))]
        other.evidence.objects("g", rows, [duplicate], {key: proof}, None, None)
        self.assertEqual(other.totals["object_deletion_substituted"], 1)
        self.assertEqual(other.totals["object_deletion_required"], 0)
        forged = deepcopy(proof)
        forged["readings"]["command"]["witness"]["left_answer"] = 2
        self.assertRaises(ValueError, ledger.evidence.objects, "g", rows, [use], {key: forged}, None, None)

    def test_measured_zero_and_unmeasured_are_different(self):
        ledger = Measurements()
        ledger.consume("g", step())
        self.assertEqual(ledger.evidence.absent("决策影响")["reason"], "missing_instrumentation")
        ledger.consume("g", dict(step(2), generated_route=dict(event="e2", before="e1", selected=[1,-1,-1],
            without=None, changed=False, served=False, experiments=0, plans=0, checks=0, matched=0, unread=0)))
        self.assertEqual(ledger.evidence.absent("决策影响")["status"], "no_opportunity")

    def test_derived_program_hash_and_actual_use_are_bound_to_both_source_events(self):
        import numpy as np
        from scripts.v22_generated_reads import GeneratedReadAudit, Prefix, original
        samples = []
        before = np.array([1, 1], dtype=np.uint8)
        for i, cmd in enumerate((1, 2, 1, 2)):
            after = np.array([3-cmd, 3-cmd], dtype=np.uint8)
            samples.append(original(dict(event_id=f"e{i+1}", before_ref=f"e{i}"), [cmd, -1, -1], before, [after]))
            before = after
        prefix = Prefix(samples, before[None, :], [1, -1, -1])
        sites, values = next(prefix.groups())
        _, changes, _ = prefix.rebound_query(values, sites)
        self.assertTrue(changes)
        first = changes[0]
        use = dict(id=first["id"], members=first["members"], status="supported", expected=2, actual=2, phase=0)
        audit = GeneratedReadAudit()
        event = dict(event="e5", repairs=changes, uses=[use])
        cases = audit.examples(prefix, dict(repairs=changes), event)
        self.assertEqual(cases[0]["issued"], "e5")
        self.assertEqual(cases[0]["program"]["conflict"], first["conflict"])
        again = audit.examples(prefix, dict(repairs=changes), dict(event, repairs=[], event="e6"))
        self.assertEqual(again[0]["issued"], "e5")
        reader = Measurements()
        for i in range(1, 5):
            reader.consume("g", step(i))
        def row(i, record, changes):
            read = dict(event=f"e{i}", before=f"e{i-1}", seal="proof", examples=record, changes=changes, counts={})
            return dict(step(i), generated_reads=read)

        reader.consume("g", row(5, cases, changes))
        reader.consume("g", row(6, again, []))
        self.assertIn("reader_reuse", reader.collisions)
        for changed in (dict(values=[1, 1]), dict(answers=[[1, 2], [1, 2]]), dict(members=[[0, 0]])):
            forged = deepcopy(again)
            forged[0]["program"].update(changed)
            self.assertRaises(ValueError, reader.consume, "g", row(7, forged, []))

    def test_non_discriminating_method_evidence_is_refused(self):
        change = dict(id="generated", count=1, outputs=2, events=["e1", "e2"], changed=True,
                      witnesses=["e1", "e2"], answers=[0, 1], projection=[[2], [3]], added_ports=[2],
                      masked="indistinguishable", purpose="terminal", method="m", refutation="r")
        def row(item):
            evidence = dict(event="e2", before="e1", repairs=[item])
            return dict(step(2), generated_methods={"repairs": 1}, method_evidence=evidence)

        reader = Measurements()
        reader.consume("g", step())
        reader.consume("g", row(change))
        self.assertIn("method_repair", reader.collisions)
        for edit in (dict(witnesses=["e1", "later"]), dict(projection=[[1], [1]]), dict(added_ports=[])):
            reader = Measurements()
            reader.consume("g", step())
            self.assertRaises(ValueError, reader.consume, "g", row(dict(change, **edit)))

    def test_feedback_with_an_independent_substitute_never_earns_unique_credit(self):
        ledger = Measurements()
        for i in (1, 2):
            ledger.notice(dict(received=[dict(id=f"n{i}", source="a", loss="b", scope="s", sites=[1])],
                               processed=[], reused=[]), dict(game="g", event="b", step=2))
            ledger.notice(dict(received=[], processed=[dict(notice=f"n{i}", revision=f"r{i}", processed="c",
                               guard=[0, 0, 1], loss="b")], reused=[]), dict(game="g", event="c", step=3))
        reuse = [dict(notice=f"n{i}", revision=f"r{i}", processed="c", loss="b", event="d", sites=[1],
                      predicted=1, without=2, actual=[1], improved=1, regressed=0) for i in (1, 2)]
        ledger.notice(dict(received=[], processed=[], reused=reuse), dict(game="g", event="d", step=4))
        self.assertEqual(ledger.totals["substituted_corrections"], 2)
        self.assertEqual(resolution(ledger.feedback, ("抽象粗细", "属性生成"))["status"], "partial")
        self.assertEqual(ledger.totals["unique_revision_improved"], 0)

    def test_late_hand_off_requires_both_frozen_commands_and_receipts(self):
        def routed(i, handoff, kind, answer=None):
            row = step(i)
            row["action"] = [i, -1, -1]
            row["generated_route"] = dict(event=row["event"], before=row["before"], selected=row["action"],
                changed=False, served=bool(kind), kind=kind, plans=1, experiments=0, checks=1, matched=1,
                handoff=handoff, without=None, evidence=dict(proposal=None, answered=answer))
            return row
        ledger = Measurements()
        ledger.consume("g", routed(1, "ready", "prepare"))
        ledger.consume("g", routed(2, "executed", "continue"))
        answer = dict(opened="e1", event="e2", program="p", predecessor="first", command=[1,-1,-1], caller=[2,-1,-1])
        ledger.consume("g", routed(3, None, None, answer))
        self.assertIn("answered_route", ledger.collisions)
        for edit in (dict(opened="e2"), dict(caller=[3,-1,-1]), dict(program=None)):
            self.assertRaises(ValueError, ledger.consume, "g", routed(4, None, None, dict(answer, **edit)))

    def test_new_observations_and_missing_instruments_are_never_relabelled_as_old_ones(self):
        from scripts.v22_blind_reads import report
        ledger = Measurements()
        ledger.observe({}, "new")
        ledger.edge(("new", "old"), "partial", {})
        ref = dict(names={1:"old", 2:"probe"}, membership={1:1, 2:1}, goals={1:"a",2:"b"},
                   views={1:"view"}, tools={1:{1,2}}, dependencies={("old","probe")}, feedback=set())
        ledger.evidence.need("probe", 0, {})
        status = report(ledger, ref, [], [])
        self.assertEqual(status["outside"]["dimensions"][0]["name"], "new")
        self.assertEqual(status["outside"]["dependencies"][0]["source"], "new")
        self.assertEqual(status["dimensions"][0]["status"], "unverified")
        self.assertEqual(status["dimensions"][1]["status"], "no_opportunity")
        self.assertEqual(status["dependencies"][0]["status"], "unverified")
        self.assertEqual(sum(status["counts"]["dimensions"].values()) + status["unresolved"]["counts"]["dimensions"], 2)

    def test_persisted_payment_chain_rejects_replacement_even_with_same_decoded_value(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from scripts.v22_blind_reads import digest, trajectories
        from scripts.v22_object_history import history_report
        from tests.bench.v22_object_closure import handoffs

        with TemporaryDirectory() as root:
            folder = Path(root)
            rows = [dict(step(), payments=[], opportunities={})]
            parts = {"steps.json": rows, "uses.json": [], "deletions.json": {},
                     "law_history.json": history_report([]),
                     "handoffs.json": handoffs("g", SimpleNamespace(rows=rows, uses=[]))}
            for name, value in parts.items():
                (folder/name).write_text(json.dumps(value))
            stamp = fingerprint([[name, digest(folder/name)] for name in parts])
            total = dict(game="g", partial=False, actions=1, commitments="seal", receipt_evidence=stamp,
                         windows=[dict(first=1, last=1, tail=True, checked=1)])
            (folder/"summary.json").write_text(json.dumps(total))
            (folder/"audit.json").write_text(json.dumps(dict(game="g", commitment_sha256="seal")))
            _, files = trajectories(folder)
            self.assertEqual(files[0]["receipt_evidence"], stamp)
            (folder/"uses.json").write_text("[]\n")
            self.assertRaises(ValueError, trajectories, folder)
