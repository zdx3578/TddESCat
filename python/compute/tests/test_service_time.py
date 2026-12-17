"""Exercise the real native transport without putting timing into a computed value."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

from tddesc_compute import worker


class TimingTests(unittest.TestCase):
    def test_valid_and_rejected_requests_keep_their_original_scope(self):
        request = dict(protocol=worker.PROTOCOL, request_id=1, snapshot="frozen", operation="capabilities",
                       backend_pin=worker.backend_pin(), input_digest=worker.digest({}),
                       config_digest="a" * 64, evidence_cutoff="frozen")
        requests = [request, dict(request, request_id=2, input_digest="b" * 64)]
        proc = subprocess.run([sys.executable, str(Path(worker.__file__).with_name("launch.py"))],
                              input="".join(json.dumps(r) + "\n" for r in requests),
                              text=True, capture_output=True, check=True)
        for line, r, status in zip(proc.stdout.splitlines(), requests, ("completed", "invalid_input"), strict=True):
            result = json.loads(line)
            timing = result.pop("service_ns")
            self.assertIs(type(timing), int)
            self.assertGreaterEqual(timing, 0)
            self.assertEqual(result["execution_status"], status)
            self.assertEqual(result, worker.handle(r))
