"""Exercise the two real compute transports and their versioned JSON schemas."""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from jsonschema import ValidationError
from tddesc_tools.toolchain import configured_host_python
from tddesc_tools.contracts import Contracts, schema_id


class ComputeTransport(unittest.TestCase):
    def test_real_backends_require_the_frozen_build_and_inputs(self):
        contracts = Contracts(Path("protocol"))
        corpus = [
            ["target/release/factor-kernel"],
            [str(configured_host_python()), "-m", "tddesc_compute.worker"],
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


    def test_signed_marginal_has_its_own_request_and_result_type(self):
        contracts = Contracts(Path("protocol"))
        command = ["target/release/factor-kernel"]
        pin = subprocess.check_output(command + ["--identity"], text=True).strip()
        payload = {"assignment": [], "layout": {"order": [], "style": "balanced"},
                   "network": {"kind": "scalar", "value": ["-11", "7"]}}
        wire = (b"{s10:assignment[]s6:layout{s5:order[]s5:styles8:balanced}"
                b"s7:network{s4:kinds6:scalars5:value[s3:-11s1:7]}}")
        request = dict(protocol="compute/v2", operation="contract_rational", request_id=1,
                       snapshot="finite", evidence_cutoff="public-prefix", backend_pin=pin,
                       input_digest=hashlib.sha256(wire).hexdigest(), config_digest="1"*64, payload=payload)
        contracts.validate(schema_id("compute/v2", "request"), request)
        response = json.loads(subprocess.check_output(command, input=json.dumps(request) + "\n", text=True))
        contracts.validate(schema_id("compute/v2", "result"), response)
        self.assertEqual(response["execution_status"], "completed")
        self.assertEqual(response["value"], {"numerator": "-11", "denominator": "7"})
        with self.assertRaises(ValidationError):
            contracts.validate(schema_id("compute/v2", "request"), dict(request, operation="count_models"))
        with self.assertRaises(ValidationError):
            contracts.validate(schema_id("compute/v2", "result"), dict(response, result_kind="Boolean"))

    @unittest.skipUnless(Path("/proc/self/exe").exists(), "requires the Linux process image")
    def test_factor_reads_the_executing_image_after_path_replacement(self):
        with tempfile.TemporaryDirectory() as temporary:
            executable = Path(temporary) / "worker"
            shutil.copy2("target/release/factor-kernel", executable)
            expected = hashlib.sha256(executable.read_bytes()).hexdigest()
            with subprocess.Popen([str(executable)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:
                replacement = Path(temporary) / "next-generation"
                replacement.write_bytes(b"next generation")
                os.replace(replacement, executable)
                packet = dict(protocol="compute/v2",request_id=1,operation="capabilities",snapshot="s",
                              evidence_cutoff="e1",input_digest=hashlib.sha256(b"{}").hexdigest(),
                              backend_pin=expected,config_digest="1"*64)
                output, _ = process.communicate(json.dumps(packet) + "\n")
            self.assertEqual(json.loads(output)["execution_status"], "completed")


if __name__ == "__main__":
    unittest.main()
