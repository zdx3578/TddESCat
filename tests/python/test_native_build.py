import errno
from hashlib import sha256
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.v14_public_prefix import frozen_replay_tree
from tddesc_tools.native_build import WORKERS, cargo_target, pin_workers
from tddesc_tools.toolchain import run_output_root, runtime_config, runtime_home, runtime_identity


class NativeWorkerStorage(unittest.TestCase):
    def test_worktrees_share_host_paths_and_frozen_configuration_stays_local(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, clear=True):
            parent = Path(directory)
            primary = parent / "project"
            checkout = parent / "worktree/linked"
            subprocess.run(["git", "init", "-q", primary], check=True)
            subprocess.run(["git", "-C", primary, "-c", "user.name=fixture", "-c", "user.email=test@localhost",
                            "commit", "-qm", "fixture", "--allow-empty"], check=True)
            subprocess.run(["git", "-C", primary, "worktree", "add", "-q", "--detach", checkout], check=True)
            config = checkout / "config/runtime.local.toml"
            config.parent.mkdir()
            config.write_text("legacy = true\n")
            self.assertEqual(runtime_config(checkout), config)
            home = parent / ".runtime/TddESCat"
            home.mkdir(parents=True)
            shared = home / config.name
            shared.write_text("native = true\n")
            for root in (primary, checkout):
                self.assertEqual(runtime_home(root), home)
                self.assertEqual(runtime_config(root), shared)
                self.assertEqual(cargo_target(root), home / "cargo-target")
            self.assertEqual(runtime_config(checkout, config), config)
            agent = checkout / "config/agent.toml"
            self.assertEqual(run_output_root(checkout, agent, "../runs"), home / "runs")
            self.assertEqual(run_output_root(checkout, agent, checkout / "runs"), checkout / "runs")
            self.assertEqual(run_output_root(checkout, agent, "custom"), config.parent / "custom")
            with patch.dict(os.environ, {"TDDESC_RUNTIME_CONFIG": str(config), "CARGO_TARGET_DIR": "different-build"}):
                self.assertEqual(runtime_config(checkout), shared)
                self.assertEqual(runtime_identity(checkout, {"native": True}),
                                 dict(path=str(shared), sha256=sha256(shared.read_bytes()).hexdigest()))
                self.assertEqual(runtime_identity(checkout, {"legacy": True}, config)["path"], str(config))
                with self.assertRaisesRegex(ValueError, "changed after loading"):
                    runtime_identity(checkout, {"native": False})
                self.assertEqual(cargo_target(checkout), checkout / "different-build")
            for name in ("config/toolchains.toml", "config/circuit-posterior.toml",
                         "julia/TddESCat/Project.toml", "julia/TddESCat/Manifest.toml",
                         "tests/julia/v14_public_replay.jl", "python/compute/src/tddesc_compute/launch.py"):
                source = checkout / name
                source.parent.mkdir(parents=True, exist_ok=True)
                source.touch()
            frozen, _digest, unchanged = frozen_replay_tree(checkout, parent / "capture")
            pinned = frozen / "config/runtime.local.toml"
            shared.write_text("native = false\n")
            self.assertTrue(unchanged())
            self.assertEqual(pinned.read_text(), "native = true\n")
            other = runtime_home(frozen) / "runtime.local.toml"
            other.parent.mkdir(parents=True, exist_ok=True)
            other.write_text("native = false\n")
            self.assertEqual(runtime_config(frozen), pinned)
            (checkout / "julia/TddESCat/Project.toml").write_text("changed source")
            self.assertFalse(unchanged())

    def test_pins_survive_rebuild_and_deduplicate_across_checkouts(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "source"
            source.mkdir()
            for i, name in enumerate(WORKERS):
                (source / name).write_bytes(bytes([i + 1]) * 65536)
            objects = base / "cache"
            a, b = base / "a", base / "b"
            for workspace in (a, b):
                pin_workers(source, workspace, objects)
            for name in WORKERS:
                target = a / "target/release" / name
                self.assertTrue(os.access(target, os.X_OK))
                self.assertTrue(target.samefile(b / "target/release" / name))
                self.assertFalse(target.samefile(source / name))
            name = WORKERS[0]
            old = a / "target/release" / name
            (source / name).write_bytes(b"next")
            pin_workers(source, b, objects)
            self.assertEqual((b / "target/release" / name).read_bytes(), b"next")
            self.assertEqual(old.read_bytes(), bytes([1]) * 65536)
            old.unlink()
            pin_workers(source, b, objects)
            self.assertEqual(len([p for p in objects.iterdir() if p.name != ".lock"]), 2)

    def test_missing_second_worker_and_cross_device_publication(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "source"
            source.mkdir()
            for name in WORKERS:
                (source / name).write_bytes(name.encode())
            with patch("os.link", side_effect=OSError(errno.EXDEV, "cross device")):
                pin_workers(source, base / "out", base / "cache")
            (source / WORKERS[0]).write_bytes(b"replacement")
            (source / WORKERS[1]).unlink()
            with self.assertRaises(FileNotFoundError):
                pin_workers(source, base / "out", base / "cache")
            for name in WORKERS:
                self.assertEqual((base / "out/target/release" / name).read_bytes(), name.encode())
