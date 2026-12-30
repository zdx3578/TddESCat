from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import v22_step_contract as steps
from tests.bench.v14_computation_process import digest


class TestStepContract(unittest.TestCase):
    def test_producer_selects_the_obligations(self):
        root = Path(__file__).resolve().parents[2]
        current = {k: (root/k).read_bytes() for k in {**steps.ROUTES, **steps.COMPONENTS}}
        self.assertTrue(steps.from_files(current))
        self.assertFalse(steps.from_files({}))
        for k in current:
            self.assertRaises(ValueError, steps.from_files, {**current, k: b""})
        with (patch.object(steps, "supplied", return_value=True),
              patch.object(steps, "revision_inputs", return_value=True)):
            steps.declaration("commit", {"step_review_version": 1})
            steps.declaration("commit", {"step_review_version": 0}, True)
            for value in (True, 0, None, "1"):
                self.assertRaises(ValueError, steps.declaration, "commit", {"step_review_version": value})
            self.assertRaises(ValueError, steps.declaration, "commit", {})
            ledger = SimpleNamespace(method_protocol=8, generated_reads=SimpleNamespace())
            steps.configure(ledger, "commit")
            self.assertTrue(ledger.step_review)
            self.assertTrue(ledger.revision_inputs)
            self.assertIsNotNone(ledger.objects)
            self.assertIsNotNone(ledger.generated_reads.semantics)
        with patch.object(steps, "supplied", return_value=False):
            steps.declaration("old", {})
            self.assertRaises(ValueError, steps.declaration, "old", {"step_review_version": 1})

    def test_isolated_ticket_requires_a_contiguous_receipt(self):
        command = [1, -1, -1]
        scope = dict(before="e0", sequence=1, command=command, isolated=True, methods=False, read=False,
                     route=False, extent=[1, 2], image=sha256(bytes([0, 1])).hexdigest())
        order = dict(version=1, scope=scope, read=None, route=None, risk=[], capability=None,
                     reader=None, methods=None, objects=None)
        order["seal"] = digest(order)
        event = dict(sequence=1, before_ref="e0", event_id="e1", action=dict(id=1), command_ref="c000000001")
        decision = dict(step_review_version=1, step_review=order, action=event["action"], before_ref="e0",
                        command_id=event["command_ref"], isolated_probe={})
        paid = dict(version=1, event="e1", seal=order["seal"], read=None, finite=None, route=None, methods=None)
        check = dict(step_review_version=1, step_review=paid, step_followup=dict(version=1, ordinal=1, event="e1",
                     sequence=1, before="e0", command=command, previous="prior", seal="next",
                     window=dict(start=1, stop=1, complete=False)))
        prior = dict(frame=[[[0, 1]]], state="NOT_FINISHED", available_actions=[1, 2])
        self.assertEqual(steps.verify(True, event, decision, check, prior, 1, "prior"), "next")
        self.assertIsNone(steps.verify(False, event, {}, {}, prior, 1, None))
        for version, d, c, n, prev in ((False, decision, check, 1, None), (True, {}, {}, 1, None),
                (True, decision, check, 2, "prior"), (True, decision, check, 1, "other"),
                (True, decision, {**check, "generated_objects": {}}, 1, "prior"),
                (True, decision, {**check, "step_review_version": True}, 1, "prior")):
            self.assertRaises(ValueError, steps.verify, version, event, d, c, prior, n, prev)
        broken = deepcopy(decision)
        broken["step_review"]["scope"]["extent"] = [2, 1]
        self.assertRaises(ValueError, steps.verify, True, event, broken, check, prior, 1, "prior")
