"""Only original signed construction metadata can select the old reader contract."""
import inspect
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.v22_phase_contract import contract_from_files, contract_at, contract_for_launch, public_contract
from scripts.v22_receipts import Receipts, inspect as inspect_receipts
from scripts.v22_prefix_review import review_prefix

ROOT = Path(__file__).resolve().parents[2]


class PhaseContractTests(unittest.TestCase):
    def test_every_real_receipt_is_strict_unless_an_origin_has_been_checked(self):
        self.assertTrue(Receipts().generated_reads.strict_regions)
        self.assertFalse(Receipts(strict_regions=False).generated_reads.strict_regions)
        self.assertIs(inspect.signature(inspect_receipts).parameters["strict_regions"].default, True)
        self.assertIn("strict_regions", inspect.signature(review_prefix).parameters)
        self.assertRaises(ValueError, Receipts, strict_regions=None)
        self.assertRaises(ValueError, Receipts, strict_regions=1)

    def test_version_is_bound_to_the_actual_generator(self):
        version = [
            "julia/TddESCat/src/GeneratedReads.jl",
            "julia/TddESCat/src/GeneratedReadSettlement.jl",
            "julia/TddESCat/src/GeneratedPhaseRegions.jl",
        ]
        current = {p: (ROOT/p).read_bytes() for p in version}
        self.assertTrue(contract_from_files(current))
        historical = {p: b"older" for p in version[:2]}
        self.assertFalse(contract_from_files(historical))
        for path in version:
            with self.subTest(path=path):
                self.assertRaises(ValueError, contract_from_files, {**current, path: b""})
        self.assertRaises(ValueError, contract_at, "HEAD")
        self.assertRaises(ValueError, contract_at, "abc")
        with patch("scripts.v22_capabilities.snapshot", side_effect=OSError):
            self.assertRaises(ValueError, contract_at, "a"*40)

    def test_checked_in_historical_producer_preserves_its_original_scope(self):
        # The original implementation baseline before generated readers. A missing
        # Git object is an error, never authority to guess an old version.
        self.assertFalse(contract_at("50cef03e7fe0daa6f7ccb7ed71ad5357ca828415"))
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        self.assertTrue(contract_at(head))
        self.assertRaises(ValueError, contract_at, head, "0"*64)
        self.assertRaises(ValueError, contract_for_launch, dict(commit=head))

    def test_untrusted_downgrade_rejected_before_processing_the_first_row(self):
        with patch("scripts.v22_phase_contract.contract_at", return_value=True):
            self.assertTrue(contract_for_launch(dict(commit="b"*40, phase_region_version=1)))
            for wrong in (None, False, True, 0, 2):
                self.assertRaises(ValueError, contract_for_launch, dict(commit="b"*40, phase_region_version=wrong))
        with patch("scripts.v22_phase_contract.contract_at", return_value=False):
            self.assertFalse(contract_for_launch(dict(commit="b"*40)))
            self.assertRaises(ValueError, contract_for_launch, dict(commit="b"*40, phase_region_version=1))

    def test_spoofed_public_supervisor_cannot_downgrade_a_verified_source(self):
        supervisor = dict(implementation_status="verified", implementation_commit="c"*40,
                          learning_build={"source_sha256": "d"*64}, solver_source_sha256="b"*64)
        with patch("scripts.v22_phase_contract.supervision", return_value=supervisor):
            self.assertRaises(ValueError, public_contract, ROOT)
            supervisor["solver_source_sha256"] = "d"*64
            with patch("scripts.v22_phase_contract.contract_at", return_value=True) as origin:
                self.assertTrue(public_contract(ROOT))
                origin.assert_called_once_with("c"*40, "d"*64)
                self.assertRaises(ValueError, public_contract, ROOT, "e"*40)


if __name__ == "__main__":
    unittest.main()
