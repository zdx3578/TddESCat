"""Retain only the programs bound to the dispatched command and proven payments."""

from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_scoped_claims import (
    ScopedAudit, checked_dispatch_uses, dispatch_uses, final_programs, program_receipts, receipt_root,
)


class ProgramReceipts(unittest.TestCase):
    sample = os.getenv("TDDE_SCOPED_PROGRAMS", Path(__file__).parents[1]/"fixtures/v22_scoped_programs.json")

    def setUp(self):
        self.cmd = [6, 1, 0]
        self.session = dict(frozen=False, scoped_use_version=5)
        self.decision = dict(action=dict(id=6, x=1, y=0), before_ref="B", scoped_use_version=5,
                             adopted_proofs=[], question_contracts=[])
        self.event = dict(sequence=8, event_id="E", completion="confirmed", action=self.decision["action"],
                          before_ref="B", response_blob="bytes")

    def freeze(self):
        d = self.decision
        d["scoped_uses"] = dict(dispatch_uses(d), applications=final_programs(d))
        return checked_dispatch_uses(self.session, d, self.event, None)

    def test_projection_protocol_is_pinned_before_any_application(self):
        d = self.decision
        self.freeze()
        for version in (True, False, -1, 1, 2, "1"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                checked_dispatch_uses(dict(self.session, quotient_path_version=version), d, self.event, None)
            with self.subTest(version=version), self.assertRaises(ValueError):
                checked_dispatch_uses(self.session, dict(d, quotient_path_version=version), self.event, None)
        self.session["quotient_path_version"] = d["quotient_path_version"] = 1
        self.assertEqual(self.freeze()["applications"], [])

    def test_phase_attribution(self):
        phase = dict(index=0, kind="indexed")
        p = dict(phase=phase, definition="phase", admission="grant", old=1, value=2, cells=[[1, 0, 1]])
        parts = [p, dict(p, cells=[]), dict(p, admission=None, definition="peer"),
                 dict(p, release=dict(fit=dict(status="blocked")))]
        call = dict(command=self.cmd, proposed=True,
                    response=dict(scope=dict(before="B", command=self.cmd), trace=dict(parts=parts), seal="seal"))
        inv = dict(command=self.cmd, participation="primary_experiment", menu=dict(calls=[call]))
        self.decision["effect_invention"] = inv
        proof = dict(seal="seal", judgment=dict(event="E", seal="seal"),
                     parts=[dict(definition=r["definition"], status="supported") for r in parts])
        for role in ("primary_experiment", "shared_experiment", "same_command"):
            inv["participation"] = role
            dispatch = self.freeze()
            self.assertEqual([r["role"] for r in dispatch["applications"]], [role, "same_command"])
            self.assertEqual([r["slot"] for r in dispatch["applications"]], [1, 3])
            settled = program_receipts(dispatch, self.decision, dict(effect_invention=proof), self.event, None)
            self.assertEqual([r["status"] for r in settled], ["supported", "supported"])
            for wrong in (dict(proof, seal="other"), dict(proof, judgment=dict(event="F", seal="seal")),
                          dict(proof, parts=[])):
                with self.assertRaises(ValueError):
                    program_receipts(dispatch, self.decision, dict(effect_invention=wrong), self.event, None)
        inv["command"] = [6, 0, 0]
        with self.assertRaises(ValueError):
            self.freeze()

    def test_trial_attribution_depends_on_exact_repair(self):
        parts = [dict(phase=dict(index=0, kind="indexed"), definition=d, admission=None,
                      old=1, value=2, cells=[[x, 0, 1]]) for x, d in enumerate(("tested", "other"))]
        call = dict(command=self.cmd, proposed=True, repairs=[dict(definition="tested")],
                    response=dict(scope=dict(before="B", command=self.cmd), trace=dict(parts=parts), seal="seal"))
        inv = dict(command=self.cmd, menu=dict(calls=[call], repair_version=1))
        self.decision["effect_invention"] = inv
        for role, test in (("primary_experiment", "primary_validation"), ("shared_experiment", "shared_validation"),
                           ("same_command", "same_command")):
            inv["participation"] = role
            actual = self.freeze()["applications"]
            self.assertEqual([r["role"] for r in actual], [test, "same_command"])
        inv["participation"] = "primary_experiment"
        call["proposed"] = False
        with self.assertRaises(ValueError):
            self.freeze()

    def test_member_returns(self):
        cmd = self.cmd
        reader = dict(scope=["port"], reference="click", axes=[], values=[], answer=[[0, 0, -1, 256]],
                      sources=["E1"])
        group = dict(kind="member", port=reader["scope"], targets=[[0, 0, 4, 4]], active=[reader])
        f = dict(command=cmd, edits=[[1, 0, 0, 4, 6]], reads=["E1"],
                 quotient=dict(enabled=False, applied=[1]))
        self.decision.update(adjacent_effect=dict(before="B", adopted=False, forecast=f, route={}),
                             quotient_bindings=[group])
        d = self.freeze()
        self.assertEqual(d["applications"][0]["role"], "prediction")
        frames = [dict(frame=[[[4]]]), dict(frame=[[[6]], [[4]]])]
        check = dict(adjacent_effect=dict(status="settled"))
        self.assertEqual(program_receipts(d, self.decision, check, self.event, frames)[0]["status"], "supported")
        frames[1]["frame"].pop()
        self.assertEqual(program_receipts(d, self.decision, check, self.event, frames)[0]["status"], "refuted")
        f["edits"].append([0, 0, 0, 4, 6])
        d = self.freeze()
        self.assertEqual(program_receipts(d, self.decision, check, self.event, frames)[0]["status"], "not_issued")
        reader["sources"] = ["missing"]
        with self.assertRaises(ValueError):
            self.freeze()

    def test_no_audience(self):
        empty = self.freeze()
        self.assertEqual(empty["applications"], [])
        self.assertEqual(program_receipts(empty, self.decision, {}, self.event, None), [])
        with self.assertRaises(ValueError):
            program_receipts(empty, self.decision, dict(adjacent_effect={}), self.event, None)
        self.decision.update(quotient_bindings=[{}])
        with self.assertRaises(ValueError):
            self.freeze()

    def test_julia_export(self):
        sample = json.loads(Path(self.sample).read_bytes())
        d, event, check = (sample[k] for k in ("decision", "event", "check"))
        payment = sample["payment"]
        expected = checked_dispatch_uses(self.session, d, event, None)
        self.assertEqual(receipt_root(event), payment["root"])
        frames = sample["frames"]
        self.assertEqual(program_receipts(expected, d, check, event, frames), payment["applications"])
        check.update(question_settlement=dict(questions=[]), scoped_settlement=payment)
        instance = ScopedAudit()

        def observe(audit, data):
            audit.observe(self.session, expected, d, data, event, {}, {}, {}, {}, frames=frames)

        observe(instance, check)
        report = instance.report()
        self.assertEqual(report["interventions"], 1)
        self.assertEqual(len(report["program_events"]), 1)
        self.assertEqual(report["program_events"][0]["root"], payment["root"])
        self.assertEqual(len(report["program_events"][0]["uses"]), 4)
        self.assertFalse(report["consumers"])
        with self.assertRaises(ValueError):
            observe(instance, check)
        changed = deepcopy(check)
        changed["scoped_settlement"]["applications"][0]["status"] = "refuted"
        with self.assertRaises(ValueError):
            observe(ScopedAudit(), changed)
        for k in ("sources", "axes", "values", "reference", "answer"):
            other = deepcopy(d)
            reader = other["quotient_bindings"][1]["active"][0]
            reader[k] = ["s3"]
            with self.subTest(key=k), self.assertRaises(ValueError):
                checked_dispatch_uses(self.session, other, event, None)
        with self.assertRaises(ValueError):
            checked_dispatch_uses(self.session, d, dict(event, action={"id": 1}), None)
        with self.assertRaises(ValueError):
            program_receipts(expected, d, check, event, [frames[0], frames[0]])
