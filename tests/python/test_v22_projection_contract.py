"""Only producer bytes plus its launch agreement select the additional client."""
import inspect
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.v22_phase_contract import (INCLUDE, PROGRAM, PROJECTOR, SETTLE, contract_at,
                                        projection_at, projection_for_launch, projection_from_files,
                                        public_contracts, public_projection)
from scripts.v22_prefix_review import review_prefix
from scripts.v22_receipts import inspect as review

ROOT = Path(__file__).resolve().parents[2]
R09 = "6adb69a229c530a415ed15ce7da4c92a3c1b112d"


class ProjectionContractTests(unittest.TestCase):
    def test_rejection_of_incomplete_build_and_launch(self):
        self.assertIs(inspect.signature(review).parameters["strict_projection"].default, True)
        self.assertIn("strict_projection", inspect.signature(review_prefix).parameters)
        files = {p: (ROOT/p).read_bytes() for p in (INCLUDE, PROGRAM, PROJECTOR, SETTLE)}
        self.assertTrue(projection_from_files(files))
        for name in files:
            self.assertRaises(ValueError, projection_from_files, {**files, name: b""})
        with patch("scripts.v22_phase_contract.projection_at", return_value=True):
            self.assertTrue(projection_for_launch(dict(commit=R09, phase_projection_version=1)))
            for v in (None, True, False, "1", 0, 2):
                self.assertRaises(ValueError, projection_for_launch, dict(commit=R09, phase_projection_version=v))
            self.assertRaises(ValueError, projection_for_launch, dict(commit=R09))

    def test_r09_and_pre_region_commit_cannot_supply_or_borrow_projection(self):
        self.assertTrue(contract_at(R09))
        for commit in (R09, "50cef03e7fe0daa6f7ccb7ed71ad5357ca828415"):
            self.assertFalse(projection_at(commit))
            self.assertFalse(projection_for_launch(dict(commit=commit)))
            self.assertRaises(ValueError, projection_for_launch, dict(commit=commit, phase_projection_version=1))
            self.assertRaises(ValueError, projection_at, commit, "a"*64)
        self.assertRaises(ValueError, projection_at, "HEAD")

    def test_public_build_source_is_part_of_projection_identity(self):
        pin = dict(implementation_status="verified", implementation_commit=R09,
                   learning_build={"source_sha256": "e"*64}, solver_source_sha256="e"*64)
        with patch("scripts.v22_phase_contract.supervision", return_value=pin):
            self.assertRaises(ValueError, public_projection, ROOT)
            with (patch("scripts.v22_phase_contract._contracts_at", return_value=(True, False)) as lookup,
                  patch("scripts.v22_phase_contract.supervision", return_value=pin) as read):
                self.assertEqual(public_contracts(ROOT, R09), (True, False))
                read.assert_called_once_with(ROOT)
                lookup.assert_called_once_with(R09, "e"*64)
            with patch("scripts.v22_phase_contract.projection_at", return_value=True) as verify:
                self.assertTrue(public_projection(ROOT, R09))
                verify.assert_called_once_with(R09, "e"*64)
                self.assertRaises(ValueError, public_projection, ROOT, "a"*40)
                pin["solver_source_sha256"] = "f"*64
                self.assertRaises(ValueError, public_projection, ROOT)
