"""A package version does not prove that its native entry point survived a copy."""
import base64
import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from tddesc_compute import worker


class NativeBinaryTests(unittest.TestCase):
    def test_same_record_does_not_hide_absence_or_non_executable_copy(self):
        good = b"original executable"
        expected = hashlib.sha256(good).digest()
        file = SimpleNamespace(hash=SimpleNamespace(mode="sha256", value=base64.urlsafe_b64encode(
            expected).decode().rstrip("=")))
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "torch_shm_manager"
            with self.assertRaisesRegex(RuntimeError, "torch_shm_manager"):
                worker.native_helper_digest(path, file)
            path.write_bytes(good)
            path.chmod(0o644)
            with self.assertRaisesRegex(RuntimeError, "torch_shm_manager"):
                worker.native_helper_digest(path, file)
            path.chmod(0o755)
            self.assertEqual(worker.native_helper_digest(path, file), expected.hex())
            path.write_bytes(b"different executable")
            with self.assertRaisesRegex(RuntimeError, "RECORD"):
                worker.native_helper_digest(path, file)

    def test_runtime_pins_the_listed_helper_without_loading_torch(self):
        package = worker.distribution("torch")
        for item in package.files:
            if str(item) == "torch/bin/torch_shm_manager":
                path = package.locate_file(item)
                with path.open("rb") as stream:
                    wanted = hashlib.file_digest(stream, "sha256").hexdigest()
                self.assertEqual(worker.native_helper_digest(path, item), wanted)
                return
        self.skipTest("This platform's package does not list the shared memory helper")
