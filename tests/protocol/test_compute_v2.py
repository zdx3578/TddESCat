"""Exercise the two real compute transports and their versioned JSON schemas."""
import hashlib
import json
import subprocess
import unittest
from pathlib import Path

from jsonschema import ValidationError
from tddesc_tools.contracts import Contracts, schema_id


class ComputeTransport(unittest.TestCase):
    def test_real_backends_require_the_frozen_build_and_inputs(self):
        contracts = Contracts(Path("protocol"))
        corpus = [
            ["target/release/factor-kernel"],
            ["python/compute/.venv/bin/python", "-m", "tddesc_compute.worker"],
        ]
        for cmd in corpus:
            with self.subTest(backend=cmd[0]):
                pin = subprocess.check_output(cmd + ["--identity"], text=True).strip()
                valid = dict(protocol="compute/v2", request_id=1, operation="capabilities",
                             snapshot="test", backend_pin=pin, config_digest="1"*64,
                             evidence_cutoff="e0", input_digest=hashlib.sha256(b"{}").hexdigest())
                bad = dict(valid, request_id=2, input_digest="0"*64)
                wrong_backend = dict(valid, request_id=3, backend_pin="1"*64)
                old = dict(valid, request_id=4, protocol="compute/v1")
                contracts.validate(schema_id("compute/v2", "request"), valid)
                with self.assertRaises(ValidationError):
                    contracts.validate(schema_id("compute/v1", "request"), valid)
                lines = "".join(json.dumps(request) + "\n" for request in (valid, bad, wrong_backend, old))
                run = subprocess.run(cmd, input=lines, text=True, capture_output=True, check=True)
                rows = [json.loads(line) for line in run.stdout.splitlines()]
                self.assertEqual(len(rows), 4)
                success, *rejected = rows
                contracts.validate(schema_id("compute/v2", "result"), success)
                self.assertEqual(success["covered_scope"], valid)
                self.assertEqual(success["read_dependencies"], [])
                for result in rejected:
                    self.assertEqual(result["execution_status"], "invalid_input")
                    self.assertEqual(result["semantic_status"], "unknown")
                    self.assertIsNone(result["covered_scope"])
                    self.assertIsNone(result["value"])


if __name__ == "__main__":
    unittest.main()
