"""A read-only second use is determined by the build, old scope and fresh evidence."""
from copy import deepcopy
from hashlib import sha256
import unittest

import numpy as np

from scripts.v22_generated_reads import GeneratedReadAudit, Prefix, original, resulting, uses_and_failures
from scripts.v22_operational import digest
from scripts.v22_phase_projection import audit_projection, projection, settle_projection
from scripts.v22_receipts import Receipts
from tests.bench.v22_phase_projection import prepare, settle


def sample(ref, phases):
    prior = np.array([1, 1], dtype=np.uint8)
    return original(dict(event_id=f"e{ref}", before_ref=f"e{ref-1}"), [2, -1, -1], prior,
                    [np.array(row, dtype=np.uint8) for row in phases])


def fixture():
    first = sample(1, [[2, 2], [3, 3], [1, 1]])
    prefix = Prefix([first], first.prior.reshape(1, 2), first.command)
    issue = dict(before="e1", command=first.command, extent=[1, 2], reads=["e0", "e1"],
                 anchor="e0", image=sha256(bytes([1, 1])).hexdigest(), phases=list(prefix.phases()),
                 status="frozen", version=1, rows=[], repairs=[], trials=[], dropped=[], untouched=2,
                 feedback=dict(process=[], use=[]), order=dict(ports=[], edges=[]))
    issue["phase_projection"] = projection(prefix, issue)
    issue["seal"] = digest(issue)
    return prefix, issue


class ProductionProjection(unittest.TestCase):
    def test_current_and_legacy_builds_cannot_exchange_readers(self):
        self.assertTrue(Receipts().generated_reads.strict_projection)
        self.assertRaises(ValueError, Receipts, strict_projection=1)
        self.assertRaises(ValueError, GeneratedReadAudit, strict_projection=None)
        prefix, issue = fixture()
        self.assertRaises(ValueError, audit_projection, prefix, issue, (), strict=False)
        self.assertRaises(ValueError, audit_projection, prefix, issue, (), strict=1)
        older = deepcopy(issue)
        del older["phase_projection"]
        self.assertIsNone(audit_projection(prefix, older, (), strict=False))
        self.assertRaisesRegex(ValueError, "missing", audit_projection, prefix, older, (), strict=True)
        self.assertIsNone(projection(prefix, dict(older, phases=[])))

    def test_exact_old_obligations_and_full_frozen_payment_match(self):
        prefix, issue = fixture()
        observed = sample(2, [[2, 5], [3, 3]])
        plan = audit_projection(prefix, issue, (), strict=True)
        payment = settle_projection(plan, observed)
        registered = prepare(prefix, issue["phases"])
        expected = settle(registered, [w.reshape(1, 2) for w in observed.windows])
        for key in ("counts", "reasons"):
            self.assertEqual(payment[key], expected[key])
        for mode in ("candidate", "raw", "joint"):
            for field in ("cells", "groups"):
                self.assertEqual(payment[field][mode], expected[field][mode])
        self.assertEqual(payment["cells"]["candidate"]["right_right"], 3)
        self.assertEqual(payment["groups"]["candidate"]["wrong_wrong"], 1)
        self.assertEqual(settle_projection(plan, None)["counts"]["boundary"], 4)
        missing = settle_projection(plan, sample(2, [[2, 2]]))
        self.assertEqual(missing["counts"]["unavailable"], 2)

    def test_positions_status_competition_and_current_identity_all_bind(self):
        prefix, issue = fixture()
        ticket = issue["phase_projection"]
        for key, changed in (("program", "p"), ("active", []), ("status", "retired"),
                             ("path", [[0, 0, 0]]), ("value", [4]), ("joint", 0)):
            other = deepcopy(issue)
            other["phase_projection"]["rows"][0][key] = changed
            self.assertRaises(ValueError, audit_projection, prefix, other, (), strict=True)
        for key, changed in (("control", True), ("version", 2), ("id", "bad"), ("rows", ticket["rows"][:1])):
            other = deepcopy(issue)
            other["phase_projection"][key] = changed
            self.assertRaises(ValueError, audit_projection, prefix, other, (), strict=True)
        for lost in ("e1", ticket["id"], ticket["rows"][0]["program"], issue["phases"][0]["id"]):
            self.assertRaises(ValueError, audit_projection, prefix, issue, [lost], strict=True)
        for lost, status in ((ticket["rows"][0]["program"], "retired"), (issue["phases"][0]["id"], "withdrawn")):
            rebound = projection(prefix, issue, [lost])
            self.assertEqual(rebound["rows"][0]["status"], status)
            replaced = dict(issue, phase_projection=rebound)
            plan = audit_projection(prefix, replaced, [lost], strict=True)
            self.assertEqual(settle_projection(plan, sample(2, [[2, 2], [3, 3]]))["reasons"][status], 2)

    def test_signed_use_rejects_a_future_edit_disconnected_source_and_repeated_receipt(self):
        prefix, issue = fixture()
        ticket = audit_projection(prefix, issue, (), strict=True)
        sample2 = sample(2, [[2, 2]])
        sample2.prior[0] = 4
        self.assertRaisesRegex(ValueError, "unbound", settle_projection, ticket, sample2)
        replay = sample(2, [[2, 2]])
        replay.event = "e0"
        self.assertRaisesRegex(ValueError, "unbound", settle_projection, ticket, replay)
        altered = deepcopy(ticket)
        altered["ticket"]["rows"][0]["value"][0] = 5
        self.assertRaisesRegex(ValueError, "changed", settle_projection, altered, sample(2, [[2, 2]]))
        prefix.samples[0].windows[-1][1] = 8
        self.assertRaisesRegex(ValueError, "disconnected", audit_projection, prefix, issue, (), strict=True)

    def test_removing_and_resealing_both_sides_fails_for_this_build(self):
        prefix, issue = fixture()
        actual = sample(2, [[2, 2], [3, 3], [1, 1]])
        plan = audit_projection(prefix, issue, (), strict=True)
        prior = dict(frame=[[[1, 1]]], available_actions=[2])
        after = dict(frame=[r.reshape(1, 2).tolist() for r in actual.windows])
        event = dict(event_id="e2", before_ref="e1", action=dict(id=2))
        decision = dict(generated_reads=issue, generated_read_version=1, adjacent_effect=dict(version=57))
        uses, failures = uses_and_failures(issue, actual, 2)
        omissions, candidates = resulting(actual, 2)
        payment = dict(event="e2", status="settled", source=issue["seal"], repairs=[],
                       omissions=omissions, candidates=candidates, uses=uses, failures=failures,
                       trials=[], waiting=0, dropped=[], feedback=dict(processed=[], received=[], reused=[], waiting=0),
                       phase_projection=settle_projection(plan, actual))

        def pay(strict):
            reader = GeneratedReadAudit(strict_projection=strict)
            reader.samples = list(prefix.samples)
            return reader.verify(event, decision, dict(generated_reads=payment), prior, after, "continuous")

        self.assertEqual(pay(True)["counts"]["phase_projection_comparable"], 4)
        copy = deepcopy(payment["phase_projection"])
        payment["phase_projection"]["counts"]["comparable"] = 1
        self.assertRaises(ValueError, pay, True)
        payment["phase_projection"] = copy
        del issue["phase_projection"], issue["seal"], payment["phase_projection"]
        payment["source"] = issue["seal"] = digest(issue)
        self.assertRaisesRegex(ValueError, "missing", pay, True)
        self.assertNotIn("phase_projection", pay(False))
