"""A verified build and complete old tickets control the missing-frame follow-up."""
from copy import deepcopy
import inspect
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from scripts.v22_generated_reads import GeneratedReadAudit, resulting, uses_and_failures
from scripts.v22_operational import digest
from scripts.v22_phase_availability import settle_availability
from scripts.v22_phase_contract import (AVAILABILITY, INCLUDE, PROGRAM, PROJECTOR, SETTLE, availability_at,
                                         availability_for_launch, availability_from_files, public_reader_contracts)
from scripts.v22_phase_projection import audit_projection, settle_projection
from scripts.v22_prefix_review import review_prefix
from scripts.v22_receipts import Receipts, inspect as review
from tests.python.test_v22_projection_receipts import fixture, sample

ROOT = Path(__file__).resolve().parents[2]
R12 = "dedf85c4ae53b80475d1b4fb1290bbe374d41a76"


class AvailabilityContract(TestCase):
    def test_only_a_complete_producer_can_enable_follow_up(self):
        paths = INCLUDE, SETTLE, PROGRAM, PROJECTOR, AVAILABILITY
        files = {name: (ROOT/name).read_bytes() for name in paths}
        self.assertTrue(availability_from_files(files))
        for path in paths:
            self.assertRaises(ValueError, availability_from_files, {**files, path: b""})
        self.assertTrue(Receipts().generated_reads.strict_availability)
        self.assertIs(inspect.signature(review).parameters["strict_availability"].default, True)
        self.assertIn("strict_availability", inspect.signature(review_prefix).parameters)
        for fake in (None, 0, 1, "true"):
            self.assertRaises(ValueError, Receipts, strict_availability=fake)
        with patch("scripts.v22_phase_contract.availability_at", return_value=True):
            self.assertTrue(availability_for_launch(dict(commit=R12, phase_availability_version=1)))
            self.assertRaises(ValueError, availability_for_launch, dict(commit=R12))
            for fake in (True, "1", 0, 2, None):
                self.assertRaises(ValueError, availability_for_launch, dict(commit=R12, phase_availability_version=fake))

    def test_preexisting_solver_may_not_borrow_the_new_reader(self):
        self.assertFalse(availability_at(R12))
        self.assertFalse(availability_for_launch(dict(commit=R12)))
        self.assertRaises(ValueError, availability_for_launch, dict(commit=R12, phase_availability_version=1))
        self.assertRaises(ValueError, availability_at, R12, "0"*64)
        pin = dict(implementation_status="verified", implementation_commit=R12,
                   learning_build={"source_sha256": "a"*64}, solver_source_sha256="a"*64)
        with patch("scripts.v22_phase_contract.supervision", return_value=pin):
            self.assertRaises(ValueError, public_reader_contracts, ROOT, R12)
            with patch("scripts.v22_phase_contract._contracts_at", return_value=(True, True, False)):
                self.assertEqual(public_reader_contracts(ROOT, R12), (True, True, False))
                self.assertRaises(ValueError, public_reader_contracts, ROOT, "b"*40)

    def test_whole_absence_cannot_be_resealed_or_laundered_as_a_future_frame(self):
        prefix, issue = fixture()
        paid = sample(2, [[1, 1]])
        prior = dict(frame=[[[1, 1]]], available_actions=[2])
        after = dict(frame=[[[1, 1]]])
        event = dict(event_id="e2", before_ref="e1", action=dict(id=2))
        decision = dict(generated_reads=issue, generated_read_version=1, adjacent_effect=dict(version=57))
        uses, failures = uses_and_failures(issue, paid, 2)
        omissions, candidates = resulting(paid, 2)
        payment = dict(event="e2", status="settled", source=issue["seal"], repairs=[],
                       omissions=omissions, candidates=candidates, uses=uses, failures=failures,
                       trials=[], waiting=0, dropped=[], feedback=dict(processed=[], received=[], reused=[], waiting=0),
                       phase_projection=settle_projection(audit_projection(prefix, issue, (), strict=True), paid))

        def verify(current, strict=True):
            ledger = GeneratedReadAudit(strict_availability=strict)
            ledger.samples = list(prefix.samples)
            return ledger.verify(event, decision, dict(generated_reads=current), prior, after, "continuous")

        self.assertEqual(verify(payment, False)["counts"]["unknown"], 2)
        self.assertRaisesRegex(ValueError, "incomplete", verify, payment)
        report, _ = settle_availability(issue, [], "e2", paid)
        current = dict(payment, phase_availability=report)
        self.assertEqual(verify(current)["counts"]["observation_received"], 1)
        self.assertEqual(verify(current)["counts"]["unknown"], 2)
        self.assertRaisesRegex(ValueError, "incomplete", verify, current, False)
        wrong = deepcopy(current)
        part = wrong["phase_availability"]["received"][0]
        part["sites"] = part["sites"][:1]
        part["id"] = "generated-availability/notice/"+digest({k: v for k, v in part.items() if k != "id"})
        self.assertRaisesRegex(ValueError, "incorrect", verify, wrong)
